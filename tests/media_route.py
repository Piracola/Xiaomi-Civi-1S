# SPDX-License-Identifier: GPL-2.0-only
"""Run the actual Xiaomi virtual LED callbacks with simulated hardware."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path


MOCK = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
#define BIT(i) (1U << (i))
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v, x) ((v) = (x))
#define max(a, b) ((a) > (b) ? (a) : (b))
#define min(a, b) ((a) < (b) ? (a) : (b))
#define max_t(t, a, b) max((t)(a), (t)(b))
#define min_t(t, a, b) min((t)(a), (t)(b))
#define clamp_t(t, x, a, b) min_t(t, max_t(t, x, a), b)
#define DIV_ROUND_CLOSEST(v, x) (((v) + (x) / 2) / (x))
#define mutex_lock(p) assert(++(*(p)) == 1)
#define mutex_unlock(p) assert(--(*(p)) == 0)
#define dev_err(p, ...) ((void)0)
#define hrtimer_active(x) (*(x))
#define FLASH_LED_TYPE_TORCH 2
#define SW_STROBE 0
#define FLASH_LED_4_CHAN 7

enum led_brightness { LED_OFF, LED_FULL = 255 };
struct led_classdev {
    const char *name, *default_trigger;
    u32 max_brightness;
    enum led_brightness brightness;
    enum led_brightness (*brightness_get)(struct led_classdev *);
    int (*brightness_set_blocking)(struct led_classdev *, enum led_brightness);
};
struct device_node {
    u32 id, max, ma;
    const char *name, *trigger;
};
struct flash_switch_data {
    bool on_timer, off_timer, enabled;
    u32 led_mask, on_time_ms, off_time_ms;
    enum led_brightness applied;
    struct led_classdev cdev;
};
struct flash_node_data {
    u32 type, id, strobe_sel, default_ires_ua, user_current_ma, max_current, current_ma;
    bool configured, enabled;
    struct { struct led_classdev led_cdev; } fdev;
};
struct platform_device { int dev; };
struct qti_flash_led {
    int users, torch_lock, num_fnodes, num_snodes;
    bool module_en, torch_owned;
    u32 chan_en_map, torch_ma, subtype, max_channels;
    struct led_classdev flashlight;
    struct flash_node_data *torch, *fnode;
    struct flash_switch_data *torch_switch, *snode;
    struct platform_device *pdev;
};

static int atomic_cmpxchg(int *a, int old, int v)
{
    int cur = *a;
    if (cur == old)
        *a = v;
    return cur;
}

static void atomic_xchg(int *a, int v) { *a = v; }

static int of_property_read_u32(struct device_node *n, const char *key, u32 *v)
{
    if (!strcmp(key, "qcom,id"))
        *v = n->id;
    else if (!strcmp(key, "qcom,flashlight-current-ma"))
        *v = n->ma;
    else if (!strcmp(key, "qcom,max-current-ma"))
        *v = n->max;
    else
        return -EINVAL;
    return 0;
}

static int of_property_read_string(struct device_node *n, const char *key,
                                   const char **v)
{
    if (!strcmp(key, "qcom,led-name"))
        *v = n->name;
    else if (!strcmp(key, "qcom,default-led-trigger"))
        *v = n->trigger;
    else
        return -EINVAL;
    return 0;
}

static int devm_led_classdev_register(int *dev, struct led_classdev *c)
{
    assert(dev && c->brightness_set_blocking && c->brightness_get && c->max_brightness);
    return 0;
}

static struct qti_flash_led led;
static int limit = 300;
static bool thermal_err, switch_err, set_err, off_err;
static u32 programmed;

static int __qti_flash_led_get_max_avail_current(struct qti_flash_led *l, int *out)
{
    assert(l == &led && led.users == -1);
    *out = limit;
    return thermal_err ? -EIO : 0;
}

static int __qti_flash_led_brightness_set(struct led_classdev *c, enum led_brightness b)
{
    assert(led.users == -1 && c == &led.torch->fdev.led_cdev && led.torch->id == 1);
    if ((b && set_err) || (!b && off_err))
        return -EIO;
    programmed = b;
    led.torch->current_ma = b;
    led.torch->configured = b != 0;
    return 0;
}

static int qti_flash_switch_enable(struct flash_switch_data *s)
{
    assert(led.users == -1 && s == led.torch_switch && s->led_mask == 2 && programmed);
    return switch_err ? -EIO : 0;
}
"""


CASES = r"""
int main(void)
{
    struct flash_switch_data sw[4] = {0};
    struct flash_node_data fn[8] = {0};
    struct platform_device pdev = {0};
    struct device_node n = {4, 1500, 300, "flashlight", "flashlight_trigger"};
    struct led_classdev *alias = &led.flashlight;

    for (int i = 0; i < 4; i++)
        sw[i].cdev.name = "other";
    /* Deliberately reorder the switches. An array index must not pick the route. */
    sw[3].cdev.name = "led:switch_2";
    sw[3].led_mask = 2;
    fn[5].type = FLASH_LED_TYPE_TORCH;
    fn[5].id = 1;
    fn[5].fdev.led_cdev.name = "led:torch_1";
    fn[5].default_ires_ua = 12500;
    fn[5].max_current = 300;
    led.pdev = &pdev;
    led.num_fnodes = 8;
    led.fnode = fn;
    led.num_snodes = 4;
    led.snode = sw;
    led.max_channels = 4;
    led.subtype = FLASH_LED_4_CHAN;

    n.id = 3;
    assert(register_flashlight(&led, &n) == -EINVAL);
    n.id = 4;
    sw[3].led_mask = 6;
    assert(register_flashlight(&led, &n) == -EINVAL);
    sw[3].led_mask = 2;
    n.ma = 0;
    assert(register_flashlight(&led, &n) == -EINVAL);
    n.ma = 300;
    assert(!register_flashlight(&led, &n));
    assert(led.torch == fn + 5 && led.torch_switch == sw + 3);
    assert(!qti_flashlight_set(alias, 0) && !qti_flashlight_get(alias));

    led.users = 1;
    assert(qti_flashlight_set(alias, 300) == -EBUSY && led.users == 1);
    led.users = 0;
    fn[4].configured = true;
    assert(qti_flashlight_set(alias, 300) == -EBUSY);
    fn[4].configured = false;
    sw[2].on_timer = true;
    assert(qti_flashlight_set(alias, 300) == -EBUSY);
    sw[2].on_timer = false;
    sw[3].off_time_ms = 110;
    assert(qti_flashlight_set(alias, 300) == -EBUSY);
    sw[3].off_time_ms = 0;

    thermal_err = true;
    assert(qti_flashlight_set(alias, 300) == -EIO && !programmed && !led.users);
    thermal_err = false;
    switch_err = true;
    assert(qti_flashlight_set(alias, 300) == -EIO && !programmed && !led.users);
    switch_err = false;
    set_err = true;
    assert(qti_flashlight_set(alias, 300) == -EIO && !programmed && !led.users);
    set_err = false;
    assert(!qti_flashlight_set(alias, 300) && programmed == 300 && led.users == -1);
    /* LED core updates brightness even on a rejected physical write. */
    sw[3].cdev.brightness = LED_FULL;
    fn[5].fdev.led_cdev.brightness = LED_OFF;
    assert(qti_flash_switch_brightness_get(&sw[3].cdev) == LED_OFF);
    assert(qti_flash_led_brightness_get(&fn[5].fdev.led_cdev) == 300);
    off_err = true;
    assert(qti_flashlight_set(alias, 0) == -EIO && led.users == -1 && led.torch_owned);
    off_err = false;
    assert(!qti_flashlight_set(alias, 0) && !programmed && !led.users);
    assert(!qti_flash_led_brightness_get(&fn[5].fdev.led_cdev));
    sw[0].enabled = true;
    sw[0].applied = LED_FULL;
    sw[0].cdev.brightness = LED_OFF;
    assert(qti_flash_switch_brightness_get(&sw[0].cdev) == LED_FULL);
    sw[0].enabled = false;
    assert(!qti_flash_switch_brightness_get(&sw[0].cdev));

    for (limit = -1; limit <= 510; limit++) {
        for (int request = 1; request <= 1500; request++) {
            int rc = qti_flashlight_set(alias, request);

            if (limit < 13) {
                assert(rc == -ERANGE && !programmed && !led.users);
                continue;
            }
            assert(!rc && led.users == -1 && !led.torch_lock);
            assert(qti_flashlight_get(alias) == programmed && programmed > 0);
            assert(programmed <= 300 && (int)programmed <= limit);
            u32 actual = DIV_ROUND_CLOSEST(programmed * 1000, 12500) * 12500;
            assert(actual <= 300000 && actual <= (u32)limit * 1000);
            assert(!qti_flashlight_set(alias, 0) && !led.users && !programmed);
        }
    }
    puts("Virtual LED: binding, exclusion, readback, error rollback, retry and 768000 requests passed");
}
"""


def test(root):
    source = (root / "drivers/leds/leds-qti-flash.c").read_text()
    getters = source.index("static enum led_brightness qti_flash_led_brightness_get(")
    after = source.index("static int __qti_flash_led_brightness_set(", getters)
    begin = source.index("static int qti_claim_torch(")
    end = source.index("static void qti_unregister_channels(", begin)
    program = MOCK + source[getters:after] + source[begin:end] + CASES
    with tempfile.TemporaryDirectory() as temp:
        exe = Path(temp) / ("route.exe" if os.name == "nt" else "route")
        subprocess.run([os.environ.get("HOSTCC", "gcc"), "-x", "c", "-std=gnu11",
                        "-Wall", "-Wextra", "-Werror", "-", "-o", str(exe)],
                       input=program.encode(), check=True, cwd=temp)
        subprocess.run([str(exe)], check=True, cwd=temp, timeout=20)


if __name__ == "__main__":
    test(Path(sys.argv[1]))
