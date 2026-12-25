// SPDX-License-Identifier: GPL-2.0-only
/* Single pending text record, matching the public Xiaomi camlog interface. */
#include <linux/device.h>
#include <linux/fs.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/poll.h>
#include <linux/printk.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/uaccess.h>
#include "compat.h"

#define CAMLOG_NAME "camlog"

static struct class *camlog_class;
static int camlog_major;
static DEFINE_MUTEX(message_lock);
static DECLARE_WAIT_QUEUE_HEAD(ready);
static char record[CAMLOG_MAX_TEXT + 1];
static size_t cursor, available;

/* The stock ABI reports a debug event. Only /dev/camlog writes carry text. */
void camlog_send_message(void);
void camlog_send_message(void)
{
	printk(KERN_DEBUG KBUILD_MODNAME ":  camlog_send_message ss  \n");
}
EXPORT_SYMBOL(camlog_send_message);

static ssize_t camlog_read(struct file *file, char __user *buf,
			    size_t count, loff_t *pos)
{
	ssize_t ret;
	loff_t offset;

	if (!count)
		return 0;
	mutex_lock(&message_lock);
	offset = cursor;
	ret = simple_read_from_buffer(buf, count, &offset, record,
				      cursor + available);
	if (ret > 0) {
		cursor = offset;
		WRITE_ONCE(available, available - ret);
	}
	mutex_unlock(&message_lock);
	return ret;
}

static ssize_t camlog_write(struct file *file, const char __user *buf,
			     size_t count, loff_t *pos)
{
	char *text;
	int len;

	if (!count)
		return 0;
	if (count > CAMLOG_MAX_TEXT)
		return -EMSGSIZE;
	text = memdup_user_nul(buf, count);
	if (IS_ERR(text))
		return PTR_ERR(text);
	mutex_lock(&message_lock);
	len = camlog_pack(record, text, count);
	if (len >= 0) {
		cursor = 0;
		WRITE_ONCE(available, len);
	}
	mutex_unlock(&message_lock);
	kfree(text);
	if (len < 0)
		return len;
	wake_up_interruptible(&ready);
	/* Stock write reports the text length, excluding the read delimiter. */
	return len ? len - 1 : 0;
}

static int camlog_release(struct inode *inode, struct file *file)
{
	wake_up_interruptible(&ready);
	return 0;
}

static __poll_t camlog_poll(struct file *file, poll_table *wait)
{
	poll_wait(file, &ready, wait);
	return READ_ONCE(available) ? EPOLLIN | EPOLLRDNORM : 0;
}

static const struct file_operations camlog_fops = {
	.owner = THIS_MODULE,
	.open = nonseekable_open,
	.release = camlog_release,
	.llseek = no_llseek,
	.poll = camlog_poll,
	.read = camlog_read,
	.write = camlog_write,
};

static int __init camlog_init(void)
{
	struct device *dev;
	int ret;

	camlog_major = register_chrdev(0, CAMLOG_NAME, &camlog_fops);
	if (camlog_major < 0)
		return camlog_major;
	camlog_class = class_create(THIS_MODULE, CAMLOG_NAME);
	if (IS_ERR(camlog_class)) {
		ret = PTR_ERR(camlog_class);
		goto unregister;
	}
	dev = device_create(camlog_class, NULL, MKDEV(camlog_major, 0),
			    NULL, CAMLOG_NAME);
	if (!IS_ERR(dev))
		return 0;
	ret = PTR_ERR(dev);
	class_destroy(camlog_class);
unregister:
	unregister_chrdev(camlog_major, CAMLOG_NAME);
	return ret;
}

static void __exit camlog_exit(void)
{
	device_destroy(camlog_class, MKDEV(camlog_major, 0));
	class_destroy(camlog_class);
	unregister_chrdev(camlog_major, CAMLOG_NAME);
}

module_init(camlog_init);
module_exit(camlog_exit);
MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("Zijin camera log compatibility device");
