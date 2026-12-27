// SPDX-License-Identifier: GPL-2.0-only
/* K9E primary panel. The UAPI is from Xiaomi's zijin-s-oss release. */
#include <linux/cdev.h>
#include <linux/fs.h>
#include <linux/k9e_fod.h>
#include <linux/kfifo.h>
#include <linux/moduleparam.h>
#include <linux/poll.h>
#include <linux/slab.h>
#include <linux/thermal.h>
#include <linux/uaccess.h>
#include <linux/ktime.h>
#include <linux/workqueue.h>

#include "dsi_display.h"
#include "k9e_display.h"
#include "k9e_uapi.h"

#define K9E_MAX_CLONE 4095U

struct k9e_record {
	struct disp_event header;
	u32 value;
};

struct k9e_reader {
	struct list_head link;
	wait_queue_head_t wait;
	struct mutex read_lock;
	DECLARE_KFIFO(events, struct k9e_record, 256);
	unsigned long mask;
	bool dead;
	bool overflow;
};

/*
 * Only the primary connector owns these endpoints. Bind/unbind serialize
 * resource ownership. Queries pin the display under access, without taking
 * that lock during user copies. Event producers can hold panel/display locks
 * and only take events_lock. Old descriptors never migrate to a new panel.
 */
static DEFINE_MUTEX(lifecycle_lock);
static DEFINE_MUTEX(access_lock);
static DEFINE_SPINLOCK(events_lock);
static LIST_HEAD(readers);
static struct dsi_display *primary;
static bool fod_off_stopped;
static struct cdev *feature;
static struct thermal_cooling_device *cooler;
static u32 clone_value;
static unsigned long cooling_state;
static char panel_name[128];
static char oled_wp[32];
module_param_string(oled_wp, oled_wp, sizeof(oled_wp), 0);

struct k9e_info32 {
	struct disp_base base;
	u32 info_len;
	u32 info;
};

#define K9E_PANEL32 _IOWR('D', 0x04, struct k9e_info32)
#define K9E_WP32    _IOWR('D', 0x05, struct k9e_info32)

/* HyperOS disp_ioctls[14] uses the same layout on both ABIs. */
struct k9e_local_hbm_req {
	struct disp_base base;
	u32 target;
};

#define K9E_SET_LOCAL_HBM _IOW('D', 0x0e, struct k9e_local_hbm_req)
static int k9e_cancel_local_hbm(struct k9e_reader *reader, void __user *ptr,
				bool fp_status);

static int read_white_point(char *buf, size_t size)
{
	if (!oled_wp[0])
		return -ENODATA;
	return scnprintf(buf, size, "%s\n", oled_wp);
}

static int doze_value(enum dsi_doze_mode_type mode)
{
	switch (mode) {
	case DSI_DOZE_MODE_NOLP:
		return DOZE_TO_NORMAL;
	case DSI_DOZE_MODE_LP_HBM:
		return DOZE_BRIGHTNESS_HBM;
	case DSI_DOZE_MODE_LP_LBM:
		return DOZE_BRIGHTNESS_LBM;
	default:
		return -ENODATA;
	}
}

static int subscribe(struct k9e_reader *reader, const struct disp_event_req *req,
		     bool enable)
{
	unsigned long flags;

	if (req->base.disp_id != MI_DISP_PRIMARY)
		return -EINVAL;
	switch (req->type) {
	case MI_DISP_EVENT_POWER:
	case MI_DISP_EVENT_BACKLIGHT:
	case MI_DISP_EVENT_FOD:
	case MI_DISP_EVENT_FPS:
	case MI_DISP_EVENT_DOZE:
	case MI_DISP_EVENT_BRIGHTNESS_CLONE:
		break;
	default:
		return -EOPNOTSUPP;
	}
	spin_lock_irqsave(&events_lock, flags);
	if (reader->dead) {
		spin_unlock_irqrestore(&events_lock, flags);
		return -ENODEV;
	}
	if (enable)
		reader->mask |= BIT(req->type);
	else
		reader->mask &= ~BIT(req->type);
	spin_unlock_irqrestore(&events_lock, flags);
	return 0;
}

static void emit_locked(u32 type, u32 value)
{
	struct k9e_reader *reader;
	struct k9e_record event = {
		.header = { .disp_id = MI_DISP_PRIMARY, .type = type,
			    .length = sizeof(event) },
		.value = value,
	};

	list_for_each_entry(reader, &readers, link) {
		if (!(reader->mask & BIT(type)))
			continue;
		if (!kfifo_put(&reader->events, event))
			WRITE_ONCE(reader->overflow, true);
		wake_up_interruptible(&reader->wait);
	}
}

static void display_event(struct dsi_display *display, u32 type, u32 value)
{
	unsigned long flags;

	spin_lock_irqsave(&events_lock, flags);
	if (display && primary == display)
		emit_locked(type, value);
	spin_unlock_irqrestore(&events_lock, flags);
}

void k9e_backlight_event(struct dsi_display *display, u32 value)
{
	/* Accepted UI level after the SDE cap, not a luminance measurement. */
	if (display && display->panel &&
	    !atomic_read(&display->panel->esd_recovery_pending))
		display_event(display, MI_DISP_EVENT_BACKLIGHT, value);
}

void k9e_power_event(struct dsi_display *display, u32 value)
{
	display_event(display, MI_DISP_EVENT_POWER, value);
}

void k9e_fps_event(struct dsi_display *display, u32 value)
{
	display_event(display, MI_DISP_EVENT_FPS, value);
}

void k9e_doze_event(struct dsi_panel *panel)
{
	unsigned long flags;
	int value = panel->k9e_aod.zero ? DOZE_TO_NORMAL : doze_value(panel->doze_mode_active);

	spin_lock_irqsave(&events_lock, flags);
	if (primary && primary->panel == panel && value >= 0)
		emit_locked(MI_DISP_EVENT_DOZE, value);
	spin_unlock_irqrestore(&events_lock, flags);
}

/* Called with panel_lock. Only the white 1000 nit template is in use.
 * The compositor icon alone can neither request HBM nor report readiness.
 */
void k9e_update_icon(struct dsi_panel *panel, bool visible)
{
	unsigned long flags;
	bool ready;

	spin_lock_irqsave(&events_lock, flags);
	ready = visible && panel->fod_ui && panel->fod_hbm_enabled &&
		panel->fod_hbm_requested && !panel->fod_hbm_dirty &&
		panel->panel_initialized && !atomic_read(&panel->esd_recovery_pending) &&
		!k9e_fod_released(panel);
	if (panel->k9e_icon_ready != ready) {
		panel->k9e_icon_ready = ready;
		if (primary && primary->panel == panel)
			emit_locked(MI_DISP_EVENT_FOD, ready ? 3 : 0);
	}
	spin_unlock_irqrestore(&events_lock, flags);
}

static int feature_open(struct inode *inode, struct file *file)
{
	struct k9e_reader *reader;
	unsigned long flags;

	reader = kzalloc(sizeof(*reader), GFP_KERNEL_ACCOUNT);
	if (!reader)
		return -ENOMEM;
	init_waitqueue_head(&reader->wait);
	mutex_init(&reader->read_lock);
	INIT_KFIFO(reader->events);
	spin_lock_irqsave(&events_lock, flags);
	if (!primary || inode->i_cdev != feature) {
		spin_unlock_irqrestore(&events_lock, flags);
		kfree(reader);
		return -ENODEV;
	}
	list_add_tail(&reader->link, &readers);
	file->private_data = reader;
	spin_unlock_irqrestore(&events_lock, flags);
	return nonseekable_open(inode, file);
}

static int feature_release(struct inode *inode, struct file *file)
{
	struct k9e_reader *reader = file->private_data;
	unsigned long flags;

	spin_lock_irqsave(&events_lock, flags);
	list_del_init(&reader->link);
	spin_unlock_irqrestore(&events_lock, flags);
	kfree(reader);
	return 0;
}

static __poll_t feature_ready(struct k9e_reader *reader)
{
	__poll_t mask = 0;

	if (READ_ONCE(reader->dead))
		return EPOLLHUP | EPOLLERR;
	if (READ_ONCE(reader->overflow))
		mask |= EPOLLERR;
	if (!kfifo_is_empty(&reader->events))
		mask |= EPOLLIN | EPOLLRDNORM;
	return mask;
}

static __poll_t feature_poll(struct file *file, poll_table *wait)
{
	struct k9e_reader *reader = file->private_data;

	poll_wait(file, &reader->wait, wait);
	return feature_ready(reader);
}

static ssize_t feature_read(struct file *file, char __user *buf, size_t size,
			    loff_t *offset)
{
	struct k9e_reader *reader = file->private_data;
	struct k9e_record event;
	unsigned long flags;
	ssize_t copied = 0;
	int rc;

	if (!size)
		return 0;
	if (size < sizeof(event))
		return -EMSGSIZE;
	size = min_t(size_t, size, sizeof(event) * kfifo_size(&reader->events));
retry:
	rc = mutex_lock_interruptible(&reader->read_lock);
	if (rc)
		return rc;
	while (size - copied >= sizeof(event)) {
		rc = 0;
		spin_lock_irqsave(&events_lock, flags);
		if (reader->dead) {
			rc = -ENODEV;
		} else if (reader->overflow) {
			if (!copied)
				WRITE_ONCE(reader->overflow, false);
			rc = -EOVERFLOW;
		} else if (!kfifo_peek(&reader->events, &event)) {
			rc = -EAGAIN;
		}
		spin_unlock_irqrestore(&events_lock, flags);
		if (rc)
			break;
		if (copy_to_user(buf + copied, &event, sizeof(event))) {
			rc = -EFAULT;
			break;
		}
		kfifo_skip(&reader->events);
		copied += sizeof(event);
	}
	mutex_unlock(&reader->read_lock);
	if (copied)
		return copied;
	if (rc == -EOVERFLOW)
		wake_up_interruptible(&reader->wait);
	if (rc != -EAGAIN || file->f_flags & O_NONBLOCK)
		return rc;
	rc = wait_event_interruptible(reader->wait, feature_ready(reader));
	if (rc)
		return rc;
	goto retry;
}

static int current_doze(struct dsi_display *display)
{
	struct dsi_panel *panel = display->panel;
	int value;

	mutex_lock(&panel->panel_lock);
	if (!panel->panel_initialized || atomic_read(&panel->esd_recovery_pending) ||
	    panel->k9e_aod.uncertain || panel->k9e_aod.mode_uncertain ||
	    panel->fod_hbm_dirty || panel->fod_hbm_enabled ||
	    panel->doze_mode_active != panel->doze_mode_requested)
		value = -EAGAIN;
	else
		value = panel->k9e_aod.zero ? DOZE_TO_NORMAL : doze_value(panel->doze_mode_active);
	mutex_unlock(&panel->panel_lock);
	return value;
}

/* MiCode reports the last scaled normal backlight and the separate UI clone. */
static int current_brightness(struct dsi_panel *panel, struct disp_brightness_req *req)
{
	int rc = 0;

	mutex_lock(&panel->panel_lock);
	if (!panel->panel_initialized || atomic_read(&panel->esd_recovery_pending) ||
	    !panel->k9e_aod.valid || panel->k9e_aod.uncertain ||
	    panel->k9e_aod.mode_uncertain || panel->fod_hbm_dirty ||
	    panel->k9e_aod.normal != panel->bl_config.real_bl_level) {
		rc = -EAGAIN;
	} else {
		req->brightness = panel->k9e_aod.normal;
		req->brightness_clone = READ_ONCE(clone_value);
	}
	mutex_unlock(&panel->panel_lock);
	return rc;
}

/* One K9E panel. Keep queued commands inside the LP session that accepted
 * them, and bound the wait for the compositor to finish a pending frame.
 */
static struct {
	u32 value;
	u32 session;
	u64 expires;
	bool pending;
} aod;

static void aod_worker(struct work_struct *work);
static DECLARE_DELAYED_WORK(aod_work, aod_worker);

static void aod_worker(struct work_struct *work)
{
	int rc;

	mutex_lock(&access_lock);
	if (!primary || !aod.pending)
		goto out;
	if (ktime_get_boottime_ns() >= aod.expires) {
		rc = -ETIMEDOUT;
	} else {
		rc = k9e_aod_apply(primary, aod.value, aod.session, aod.expires);
		if (rc == -EBUSY || rc == -EAGAIN) {
			if (ktime_get_boottime_ns() >= aod.expires)
				rc = -ETIMEDOUT;
			else if (queue_delayed_work(system_freezable_wq, &aod_work,
						    msecs_to_jiffies(16)))
				goto out;
		}
	}
	aod.pending = false;
	if (rc)
		pr_warn_ratelimited("K9E: deferred AOD request failed: %d\n", rc);
out:
	mutex_unlock(&access_lock);
}

static int submit_doze(struct k9e_reader *reader, struct device *dev,
		       const struct disp_doze_brightness_req *req)
{
	struct dsi_panel *panel;
	bool nonblock = req->base.flag == MI_DISP_FLAG_NONBLOCK;
	u64 expires = 0;
	u32 session;
	int rc = 0;

	if (req->base.disp_id != MI_DISP_PRIMARY ||
	    req->base.flag > MI_DISP_FLAG_NONBLOCK ||
	    req->doze_brightness >= DOZE_BRIGHTNESS_MAX)
		return -EINVAL;
	if (nonblock)
		expires = ktime_get_boottime_ns() + 250 * NSEC_PER_MSEC;
	if (!k9e_aod_lock(&access_lock, nonblock))
		return -EBUSY;
	if (!primary || (reader && reader->dead) || (dev && dev != primary->dev)) {
		rc = -ENODEV;
		goto out;
	}
	if (aod.pending) {
		rc = -EBUSY;
		goto out;
	}
	panel = primary->panel;
	if (!k9e_aod_lock(&panel->panel_lock, nonblock)) {
		rc = -EBUSY;
		goto out;
	}
	session = panel->k9e_aod.session;
	if (!panel->panel_initialized || atomic_read(&panel->esd_recovery_pending) ||
	    panel->fod_hbm_requested || panel->fod_hbm_enabled || panel->fod_hbm_dirty ||
	    panel->k9e_aod.mode_uncertain || panel->doze_mode_active == DSI_DOZE_MODE_NOLP)
		rc = -EAGAIN;
	mutex_unlock(&panel->panel_lock);
	if (rc)
		goto out;

	if (nonblock) {
		if (ktime_get_boottime_ns() >= expires) {
			rc = -ETIMEDOUT;
			goto out;
		}
		aod.value = req->doze_brightness;
		aod.session = session;
		aod.expires = expires;
		aod.pending = queue_delayed_work(system_freezable_wq, &aod_work, 0);
		if (!aod.pending)
			rc = -EBUSY;
	} else {
		rc = k9e_aod_apply(primary, req->doze_brightness, session, 0);
	}
out:
	mutex_unlock(&access_lock);
	return rc;
}

static long feature_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct k9e_reader *reader = file->private_data;
	void __user *ptr = (void __user *)arg;
	struct disp_event_req event;
	struct disp_panel_info info;
	struct k9e_info32 info32;
	struct disp_version version = { .version = MI_DISP_FEATURE_VERSION };
	struct disp_brightness_req brightness = {};
	struct disp_fps_info fps = {};
	struct disp_doze_brightness_req doze = {};
	char name[sizeof(panel_name)];
	u32 len;
	int rc = 0;

	if (READ_ONCE(reader->dead))
		return -ENODEV;
	switch (cmd) {
	case MI_DISP_IOCTL_SET_FEATURE:
		/* Preserve the original ioctl set for read-only event listeners. */
		if (!(file->f_mode & FMODE_WRITE))
			return -ENOTTY;
		return k9e_cancel_local_hbm(reader, ptr, true);
	case K9E_SET_LOCAL_HBM:
		if (!(file->f_mode & FMODE_WRITE))
			return -EBADF;
		return k9e_cancel_local_hbm(reader, ptr, false);
	case MI_DISP_IOCTL_SET_DOZE_BRIGHTNESS:
		if (!(file->f_mode & FMODE_WRITE))
			return -EBADF;
		if (copy_from_user(&doze, ptr, sizeof(doze)))
			return -EFAULT;
		return submit_doze(reader, NULL, &doze);
	case MI_DISP_IOCTL_REGISTER_EVENT:
	case MI_DISP_IOCTL_DEREGISTER_EVENT:
		if (copy_from_user(&event, ptr, sizeof(event)))
			return -EFAULT;
		return subscribe(reader, &event, cmd == MI_DISP_IOCTL_REGISTER_EVENT);
	case MI_DISP_IOCTL_GET_PANEL_INFO:
	case MI_DISP_IOCTL_GET_WP_INFO:
		if (copy_from_user(&info, ptr, sizeof(info)))
			return -EFAULT;
		if (info.base.disp_id != MI_DISP_PRIMARY)
			return -EINVAL;
		break;
	case K9E_PANEL32:
	case K9E_WP32:
		if (copy_from_user(&info32, ptr, sizeof(info32)))
			return -EFAULT;
		if (info32.base.disp_id != MI_DISP_PRIMARY)
			return -EINVAL;
		info.info_len = info32.info_len;
		info.info = (char __user *)(uintptr_t)info32.info;
		break;
	case MI_DISP_IOCTL_VERSION:
	case MI_DISP_IOCTL_GET_BRIGHTNESS:
	case MI_DISP_IOCTL_GET_FPS:
	case MI_DISP_IOCTL_GET_DOZE_BRIGHTNESS:
		/* These _IOR requests have no display ID input. */
		break;
	default:
		return -ENOTTY;
	}

	mutex_lock(&access_lock);
	if (reader->dead || !primary) {
		rc = -ENODEV;
	} else if (cmd == MI_DISP_IOCTL_GET_PANEL_INFO || cmd == K9E_PANEL32) {
		strscpy(name, panel_name, sizeof(name));
	} else if (cmd == MI_DISP_IOCTL_GET_WP_INFO || cmd == K9E_WP32) {
		rc = read_white_point(name, sizeof(name));
		if (rc > 0)
			rc = 0;
	} else if (cmd == MI_DISP_IOCTL_GET_BRIGHTNESS) {
		rc = current_brightness(primary->panel, &brightness);
	} else if (cmd == MI_DISP_IOCTL_GET_FPS) {
		rc = dsi_display_get_fps(primary, &fps.fps);
	} else if (cmd == MI_DISP_IOCTL_GET_DOZE_BRIGHTNESS) {
		rc = current_doze(primary);
		if (rc >= 0) {
			doze.doze_brightness = rc;
			rc = 0;
		}
	}
	mutex_unlock(&access_lock);
	if (rc)
		return rc;

	if (cmd == MI_DISP_IOCTL_VERSION)
		return copy_to_user(ptr, &version, sizeof(version)) ? -EFAULT : 0;
	if (cmd == MI_DISP_IOCTL_GET_BRIGHTNESS)
		return copy_to_user(ptr, &brightness, sizeof(brightness)) ? -EFAULT : 0;
	if (cmd == MI_DISP_IOCTL_GET_FPS)
		return copy_to_user(ptr, &fps, sizeof(fps)) ? -EFAULT : 0;
	if (cmd == MI_DISP_IOCTL_GET_DOZE_BRIGHTNESS)
		return copy_to_user(ptr, &doze, sizeof(doze)) ? -EFAULT : 0;

	len = min_t(u32, info.info_len, strlen(name));
	info.info_len = strlen(name);
	if (info.info && len && copy_to_user(info.info, name, len))
		return -EFAULT;
	if (cmd == K9E_PANEL32 || cmd == K9E_WP32) {
		info32.info_len = info.info_len;
		return copy_to_user(ptr, &info32, sizeof(info32)) ? -EFAULT : 0;
	}
	return copy_to_user(ptr, &info, sizeof(info)) ? -EFAULT : 0;
}

static const struct file_operations feature_ops = {
	.owner = THIS_MODULE,
	.open = feature_open,
	.release = feature_release,
	.read = feature_read,
	.poll = feature_poll,
	.unlocked_ioctl = feature_ioctl,
#ifdef CONFIG_COMPAT
	.compat_ioctl = compat_ptr_ioctl,
#endif
	.llseek = no_llseek,
};

static ssize_t doze_brightness_show(struct device *dev,
				   struct device_attribute *attr, char *buf)
{
	struct dsi_display *display = dev_get_drvdata(dev);
	int value = current_doze(display);

	if (value < 0)
		return value;
	return sysfs_emit(buf, "%d\n", value);
}
static ssize_t doze_brightness_store(struct device *dev,
				    struct device_attribute *attr,
				    const char *buf, size_t count)
{
	struct disp_doze_brightness_req req = {};
	int rc = kstrtou32(buf, 10, &req.doze_brightness);

	if (rc)
		return rc;
	rc = submit_doze(NULL, dev, &req);
	if (rc)
		return rc;
	return count;
}
static DEVICE_ATTR_RW(doze_brightness);

static ssize_t wp_info_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	return read_white_point(buf, PAGE_SIZE);
}
static DEVICE_ATTR_RO(wp_info);

static ssize_t max_brightness_clone_show(struct device *dev,
					struct device_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%u\n", K9E_MAX_CLONE);
}
static DEVICE_ATTR_RO(max_brightness_clone);

static ssize_t brightness_clone_show(struct device *dev,
				    struct device_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%u\n", READ_ONCE(clone_value));
}

static ssize_t brightness_clone_store(struct device *dev,
				     struct device_attribute *attr,
				     const char *buf, size_t count)
{
	unsigned long flags;
	u32 value;
	int rc;

	rc = kstrtou32(buf, 10, &value);
	if (rc)
		return rc;
	if (value > K9E_MAX_CLONE)
		return -ERANGE;
	spin_lock_irqsave(&events_lock, flags);
	if (!primary || primary != dev_get_drvdata(dev)) {
		spin_unlock_irqrestore(&events_lock, flags);
		return -ENODEV;
	}
	WRITE_ONCE(clone_value, value);
	emit_locked(MI_DISP_EVENT_BRIGHTNESS_CLONE, value);
	spin_unlock_irqrestore(&events_lock, flags);
	return count;
}
static DEVICE_ATTR_RW(brightness_clone);

static struct attribute *k9e_attrs[] = {
	&dev_attr_wp_info.attr,
	&dev_attr_doze_brightness.attr,
	&dev_attr_brightness_clone.attr,
	&dev_attr_max_brightness_clone.attr,
	NULL,
};
static const struct attribute_group k9e_group = { .attrs = k9e_attrs };

/* K9E uses userspace thermal dimming. The regular panel cap stays in SDE. */
static int clone_max(struct thermal_cooling_device *cdev, unsigned long *state)
{
	*state = K9E_MAX_CLONE;
	return 0;
}

static int clone_get(struct thermal_cooling_device *cdev, unsigned long *state)
{
	*state = READ_ONCE(cooling_state);
	return 0;
}

static int clone_set(struct thermal_cooling_device *cdev, unsigned long state)
{
	if (state > K9E_MAX_CLONE)
		return -EINVAL;
	if (xchg(&cooling_state, state) != state)
		sysfs_notify(&cdev->device.kobj, NULL, "cur_state");
	return 0;
}

static struct thermal_cooling_device_ops clone_ops = {
	.get_max_state = clone_max,
	.get_cur_state = clone_get,
	.set_cur_state = clone_set,
};

static int register_features(struct dsi_display *display, struct device_node *mdp)
{
	struct device *dev;
	struct cdev *cdev;
	const char *name;
	dev_t number;
	int rc;

	name = strrchr(display->name, ',');
	name = name ? name + 1 : display->name;
	if (!*name || snprintf(panel_name, sizeof(panel_name),
			       "panel_name=%s\n", name) >= sizeof(panel_name))
		return -EINVAL;
	rc = alloc_chrdev_region(&number, 0, 1, "disp_feature");
	if (rc)
		return rc;
	cdev = cdev_alloc();
	if (!cdev) {
		rc = -ENOMEM;
		goto free_number;
	}
	cdev->ops = &feature_ops;
	cdev->owner = THIS_MODULE;
	rc = cdev_add(cdev, number, 1);
	if (rc) {
		kobject_put(&cdev->kobj);
		goto free_number;
	}

	/* MiCode initializes the permitted brightness to zero (maximum state). */
	cooling_state = K9E_MAX_CLONE;
	clone_value = 0;
	cooler = thermal_of_cooling_device_register(mdp, "brightness0-clone",
						    NULL, &clone_ops);
	if (IS_ERR_OR_NULL(cooler)) {
		rc = cooler ? PTR_ERR(cooler) : -ENODEV;
		goto del_cdev;
	}
	dev = device_create(display->class, NULL, number, NULL, "disp_feature");
	if (IS_ERR(dev)) {
		rc = PTR_ERR(dev);
		goto del_cooler;
	}
	rc = sysfs_create_group(&display->dev->kobj, &k9e_group);
	if (rc)
		goto del_dev;

	mutex_lock(&access_lock);
	spin_lock_irq(&events_lock);
	feature = cdev;
	primary = display;
	fod_off_stopped = false;
	spin_unlock_irq(&events_lock);
	mutex_unlock(&access_lock);
	return 0;

del_dev:
	device_destroy(display->class, number);
del_cooler:
	thermal_cooling_device_unregister(cooler);
del_cdev:
	cdev_del(cdev);
free_number:
	unregister_chrdev_region(number, 1);
	return rc;
}

/* The input path holds report_mutex and may run during panel transitions.
 * Never take a sleeping display lock or issue a DSI command from it.
 */
static bool contact_down;

/* The touch callback never queues a panel write. A withdrawal made under
 * panel_lock may arm one OFF for the cancelled session. events_lock also
 * serializes publication against unbind, which drains both workers.
 */
static struct {
	u64 session;
	u64 expires;
} fod_off;

static void fod_off_worker(struct work_struct *work);
static DECLARE_DELAYED_WORK(fod_off_work, fod_off_worker);

void k9e_queue_fod_off(struct dsi_panel *panel)
{
	unsigned long flags;

	if (!panel->k9e_alpha.valid || !panel->fod_hbm_enabled || panel->fod_hbm_dirty)
		return;
	spin_lock_irqsave(&events_lock, flags);
	if (primary && primary->panel == panel && !fod_off_stopped) {
		fod_off.session = panel->k9e_fod_session;
		fod_off.expires = ktime_get_boottime_ns() + 250 * NSEC_PER_MSEC;
		queue_delayed_work(system_freezable_wq, &fod_off_work, 0);
	}
	spin_unlock_irqrestore(&events_lock, flags);
}

static void fod_off_worker(struct work_struct *work)
{
	unsigned long flags;
	u64 session, expires;
	int rc;

	mutex_lock(&access_lock);
	if (!primary || fod_off_stopped)
		goto out;
	spin_lock_irqsave(&events_lock, flags);
	session = fod_off.session;
	expires = fod_off.expires;
	spin_unlock_irqrestore(&events_lock, flags);

	if (ktime_get_boottime_ns() >= expires) {
		rc = -ETIMEDOUT;
	} else {
		rc = k9e_fod_off_apply(primary, session, expires);
		if ((rc == -EBUSY || rc == -EAGAIN) &&
		    ktime_get_boottime_ns() < expires) {
			queue_delayed_work(system_freezable_wq, &fod_off_work,
					   msecs_to_jiffies(16));
			goto out;
		}
	}
	if (rc && rc != -ECANCELED)
		pr_warn_ratelimited("K9E: deferred local HBM exit failed: %d\n", rc);
out:
	mutex_unlock(&access_lock);
}

/* Finish any in-flight OFF before shutdown or encoder teardown starts. */
void k9e_stop_fod_off(struct drm_device *dev)
{
	unsigned long flags;

	mutex_lock(&access_lock);
	spin_lock_irqsave(&events_lock, flags);
	if (primary && primary->drm_dev == dev)
		fod_off_stopped = true;
	spin_unlock_irqrestore(&events_lock, flags);
	mutex_unlock(&access_lock);
}

static void contact_release_worker(struct work_struct *work)
{
	mutex_lock(&access_lock);
	if (primary)
		dsi_panel_drop_released_fod(primary->panel);
	mutex_unlock(&access_lock);
}
static DECLARE_WORK(contact_release, contact_release_worker);

/* events_lock serializes release tokens with icon publication and unbind. */
static void k9e_release_locked(struct dsi_panel *panel, u64 session)
{
	if (session && READ_ONCE(panel->k9e_release_session) != session) {
		WRITE_ONCE(panel->k9e_release_session, session);
		schedule_work(&contact_release);
	}
}

void k9e_forget_contact(struct dsi_panel *panel, bool reset)
{
	unsigned long flags;

	spin_lock_irqsave(&events_lock, flags);
	/* UP and a fresh DOWN can race the icon withdrawal. In that case
	 * the old session was already released and the new contact survives.
	 */
	if (primary && primary->panel == panel &&
	    (reset || !k9e_fod_released(panel)))
		contact_down = false;
	spin_unlock_irqrestore(&events_lock, flags);
}

void k9e_fod_contact(bool down)
{
	struct dsi_panel *panel;
	unsigned long flags;

	spin_lock_irqsave(&events_lock, flags);
	if (!primary || down == contact_down)
		goto out;
	contact_down = down;
	if (!down) {
		panel = primary->panel;
		k9e_release_locked(panel, READ_ONCE(panel->k9e_fod_session));
	}
out:
	spin_unlock_irqrestore(&events_lock, flags);
}
EXPORT_SYMBOL_GPL(k9e_fod_contact);

/* K9E has two withdrawal paths. The daemon uses target zero, while
 * SurfaceFlinger sends feature 12 and a one-byte low-light permission.
 * Snapshot before either user copy. A delayed stop must not cancel a new
 * session, alter physical touch state or grant permission for a later start.
 */
static int k9e_cancel_local_hbm(struct k9e_reader *reader, void __user *ptr,
				bool fp_status)
{
	unsigned long flags;
	u64 session;
	int rc = 0;

	spin_lock_irqsave(&events_lock, flags);
	if (reader->dead || !primary || fod_off_stopped) {
		spin_unlock_irqrestore(&events_lock, flags);
		return -ENODEV;
	}
	session = READ_ONCE(primary->panel->k9e_fod_session);
	spin_unlock_irqrestore(&events_lock, flags);

	if (fp_status) {
		enum { K9E_KEYGUARD_DETECT_STOP = 8 };
		struct disp_feature_req req;
		u8 low_light;

		if (copy_from_user(&req, ptr, sizeof(req)))
			return -EFAULT;
		if (req.feature_id != DISP_FEATURE_FP_STATUS)
			return -ENOTTY;
		if (req.base.disp_id != MI_DISP_PRIMARY ||
		    req.base.flag > MI_DISP_FLAG_NONBLOCK ||
		    req.rx_len || req.tx_len > 1)
			return -EINVAL;
		switch (req.feature_val) {
		case ENROLL_STOP:
		case AUTH_STOP:
		case HEART_RATE_STOP:
		case K9E_KEYGUARD_DETECT_STOP:
			break;
		default:
			return -EOPNOTSUPP;
		}
		/* Zero-length fields have no pointer semantics on the stock ABI. */
		if (req.tx_len) {
			if (copy_from_user(&low_light, (void __user *)(uintptr_t)req.tx_ptr,
					   sizeof(low_light)))
				return -EFAULT;
			if (low_light > 1)
				return -EINVAL;
		}
	} else {
		struct k9e_local_hbm_req req;

		if (copy_from_user(&req, ptr, sizeof(req)))
			return -EFAULT;
		if (req.base.disp_id != MI_DISP_PRIMARY ||
		    req.base.flag > MI_DISP_FLAG_NONBLOCK)
			return -EINVAL;
		if (req.target)
			return -EOPNOTSUPP;
	}

	/* The panel worker checks fod_hbm_requested under panel_lock.
	 * A request can still be publishing that flag for this session.
	 */
	spin_lock_irqsave(&events_lock, flags);
	if (reader->dead || !primary || fod_off_stopped)
		rc = -ENODEV;
	else if (session != READ_ONCE(primary->panel->k9e_fod_session))
		rc = -ECANCELED;
	else
		k9e_release_locked(primary->panel, session);
	spin_unlock_irqrestore(&events_lock, flags);
	return rc;
}

void k9e_display_bind(struct dsi_display *display)
{
	struct device_node *node, *mdp;
	u32 max_clone, cells;
	int rc;

	BUILD_BUG_ON(sizeof(struct k9e_record) != sizeof(struct disp_event_resp) + 4);
	BUILD_BUG_ON(sizeof(struct disp_panel_info) != sizeof(struct disp_wp_info));
	BUILD_BUG_ON(offsetof(struct disp_panel_info, info) != offsetof(struct disp_wp_info, info));
	if (!display || !display->class || !display->dev || !display->panel ||
	    !display->drm_dev || !display->drm_dev->dev || display->fw ||
	    !display->name || display->trusted_vm_env ||
	    display->display_selection_type != DSI_PRIMARY ||
	    !display->panel->k9e_alpha.valid)
		return;
	node = display->panel_node;
	mdp = display->drm_dev->dev->of_node;
	if (!node || !mdp || of_property_read_u32(mdp, "#cooling-cells", &cells) ||
	    cells != 2 || !of_property_read_bool(node, "mi,thermal-dimming-flag") ||
	    of_property_read_bool(node, "mi,step-hbm-flag") ||
	    of_property_read_u32(node, "mi,max-brightness-clone", &max_clone) ||
	    max_clone != K9E_MAX_CLONE) {
		pr_err("K9E: inconsistent display cooling description\n");
		return;
	}
	mutex_lock(&lifecycle_lock);
	rc = primary ? -EBUSY : register_features(display, mdp);
	mutex_unlock(&lifecycle_lock);
	if (rc)
		pr_err("K9E: cannot register display features: %d\n", rc);
}

void k9e_display_unbind(struct dsi_display *display)
{
	struct k9e_reader *reader, *next;
	dev_t number;

	mutex_lock(&lifecycle_lock);
	if (!display || primary != display) {
		mutex_unlock(&lifecycle_lock);
		return;
	}
	mutex_lock(&access_lock);
	spin_lock_irq(&events_lock);
	primary = NULL;
	contact_down = false;
	aod.pending = false;
	list_for_each_entry_safe(reader, next, &readers, link) {
		list_del_init(&reader->link);
		WRITE_ONCE(reader->dead, true);
		wake_up_interruptible(&reader->wait);
	}
	spin_unlock_irq(&events_lock);
	mutex_unlock(&access_lock);

	cancel_work_sync(&contact_release);
	cancel_delayed_work_sync(&fod_off_work);
	cancel_delayed_work_sync(&aod_work);
	mutex_lock(&display->display_lock);
	display->k9e_power = K9E_POWER_OFF;
	mutex_unlock(&display->display_lock);
	number = feature->dev;
	sysfs_remove_group(&display->dev->kobj, &k9e_group);
	device_destroy(display->class, number);
	thermal_cooling_device_unregister(cooler);
	cdev_del(feature);
	unregister_chrdev_region(number, 1);
	mutex_unlock(&lifecycle_lock);
}
