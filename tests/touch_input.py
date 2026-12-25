#!/usr/bin/env python3
"""Replay synthetic contacts through the actual K9E input-report C functions."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from touch_lifecycle import function, ordered


def build_test(kernel):
    path = kernel / "drivers/input/touchscreen/synaptics_s3908p/synaptics_tcm_touch.c"
    src = path.read_text(encoding="utf-8")
    ordered(function(src, "touch_report"), "mutex_lock(&touch_hcd->report_mutex)",
            "touch_parse_report()", "touch_update_fod_slot()", "ABS_MT_POSITION_Y",
            "touch_report_fod_width(idx)", "mutex_unlock(&touch_hcd->report_mutex)")
    ordered(function(src, "touch_set_input_reporting"),
            "WRITE_ONCE(touch_hcd->init_touch_ok, false)", "touch_free_objects(",
            "mutex_lock(&touch_hcd->report_mutex)", "touch_check_input_params()",
            "touch_set_input_dev()", "WRITE_ONCE(touch_hcd->init_touch_ok, !retval",
            "mutex_unlock(&touch_hcd->report_mutex)")
    types = src[src.index("#define TYPE_B_PROTOCOL"):src.index("#define CENTER_X_MONA")]
    functions = ("touch_clear_fod_width", "touch_fod_down_event", "touch_fod_up_event",
                 "touch_release_slots_locked", "touch_free_objects", "touch_update_fod_slot",
                 "touch_report_fod_width",
                 "touch_report", "touch_set_input_params", "touch_check_input_params",
                 "touch_flush_slots")
    return MOCKS + types + "".join(function(src, name) for name in functions) + REPLAY


MOCKS = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdlib.h>
#define WAKEUP_GESTURE 1
#define READ_ONCE(v) (v)
#define LOGD(...) ((void)0)
#define LOGN(...) ((void)0)
#define LOGI(...) ((void)0)
#define LOGE(...) ((void)tcm_hcd)
#define min(a,b) ((a) < (b) ? (a) : (b))
#define kfree(p) free(p)
#define kzalloc(n,f) calloc(1,n)
#define kcalloc(n,s,f) (fail_alloc ? NULL : calloc(n,s))
#define le2_to_uint(p) ((unsigned int)(p)[0] | ((unsigned int)(p)[1] << 8))
struct syna_tcm_board_data { bool swap_axes, x_flip, y_flip; } board;
struct hw { struct syna_tcm_board_data *bdata; } hw = { &board };
struct syna_tcm_hcd {
    struct hw *hw_if;
    bool in_suspend, in_suspending, wakeup_gesture_enabled;
    bool fod_display_enabled, fod_enabled, finger_unlock_status, fod_finger;
    int palm_sensor_enable, palm_enable_status;
} control = { .hw_if = &hw };
struct input_dev { int slot; } dev;
struct mutex { bool held; };
struct syna_tcm_buffer { int unused; };
enum { ABS_MT_WIDTH_MAJOR=0x32, ABS_MT_WIDTH_MINOR, ABS_MT_POSITION_X=0x35,
       ABS_MT_POSITION_Y, BTN_INFO=0x152, BTN_TOUCH, BTN_TOOL_FINGER,
       KEY_GOTO, KEY_WAKEUP, INPUT_MT_DIRECT, MT_TOOL_FINGER };
struct sample { int major, minor, x, y; bool active; } state[3];
static unsigned int writes[3], registered;
static bool key, touching, tool;
static bool fail_alloc;
static void (*before_lock)(void);
static int slots_rc, parse_rc, parses;
static void mutex_lock(struct mutex *m)
{
    assert(!m->held);
    if (before_lock) before_lock();
    m->held = true;
}
static void mutex_unlock(struct mutex *m) { assert(m->held); m->held = false; }
static void update_palm_sensor_value(int v) { assert(0); }
static int touch_parse_report(void) { ++parses; return parse_rc; }
static int input_mt_init_slots(struct input_dev *d, int count, int flags)
{
    assert(count == 3 && flags == INPUT_MT_DIRECT);
    return slots_rc;
}
static void input_set_abs_params(struct input_dev *d, int code, int lo, int hi, int f, int flat)
{
    assert(!lo && !f && !flat);
    switch (code) {
    case ABS_MT_WIDTH_MAJOR: assert(hi == 100); registered |= 1; break;
    case ABS_MT_WIDTH_MINOR: assert(hi == 100); registered |= 2; break;
    case ABS_MT_POSITION_X: assert(hi == 1200); registered |= 4; break;
    case ABS_MT_POSITION_Y: assert(hi == 2400); registered |= 8; break;
    default: assert(0);
    }
}
static void input_mt_slot(struct input_dev *d, unsigned int slot)
{
    assert(slot < 3);
    d->slot = slot;
}
static void input_mt_report_slot_state(struct input_dev *d, int tool, bool active)
{
    struct sample *s = &state[d->slot];
    if (!active) assert(!s->major && !s->minor);
    s->active = active;
}
static void input_report_key(struct input_dev *d, int code, int value)
{
    if (code == BTN_INFO) key = value;
    if (code == BTN_TOUCH) touching = value;
    if (code == BTN_TOOL_FINGER) tool = value;
}
static void input_report_abs(struct input_dev *d, int code, unsigned int v)
{
    struct sample *s = &state[d->slot];
    assert(s->active);
    switch (code) {
    case ABS_MT_WIDTH_MAJOR: assert(v <= 100); s->major = v; writes[d->slot]++; break;
    case ABS_MT_WIDTH_MINOR: assert(v <= 100); s->minor = v; writes[d->slot]++; break;
    case ABS_MT_POSITION_X: s->x = v; break;
    case ABS_MT_POSITION_Y: s->y = v; break;
    default: assert(0);
    }
}
static void input_sync(struct input_dev *d)
{
    if (!key)
        for (int i = 0; i < 3; i++) assert(!state[i].major && !state[i].minor);
}
"""

REPLAY = r"""
static void unregister_input(void) { touch_hcd->input_dev = NULL; }
static void stop_reporting(void) { touch_hcd->init_touch_ok = false; }

int main(void)
{
    struct object_data contacts[3] = {
        { .status = FINGER, .x_pos = 20, .y_pos = 40 },
        { .status = GLOVED_FINGER, .x_pos = 320, .y_pos = 384 },
        { .status = FINGER, .x_pos = 44, .y_pos = 48 },
    };
    struct touch_hcd ctx = {
        .tcm_hcd = &control, .input_dev = &dev, .init_touch_ok = true,
        .max_objects = 3, .max_x = 1200, .max_y = 2400,
        .touch_data = { .object_data = contacts, .gesture_data = {
            .x_pos = {64, 1}, .y_pos = {128, 1}, .area = {13, 70},
        } },
    };
    struct touch_data *data = &ctx.touch_data;
    touch_hcd = &ctx;
    slots_rc = -ENOMEM;
    assert(touch_set_input_params() == -ENOMEM);
    slots_rc = 0;
    assert(!touch_set_input_params() && registered == 15);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    touch_report(); /* Disabled: only ordinary contacts and positions. */
    assert(touching && !key && !writes[0] && !writes[1] && !writes[2]);
    assert(state[0].x == 20 && state[1].y == 384 && state[2].x == 44);
    control.fod_enabled = control.finger_unlock_status = true;
    board.x_flip = true;
    touch_report();
    assert(key && state[1].x == 880 && state[1].minor == 13 && state[1].major == 70);
    assert(!writes[0] && writes[1] == 2 && !writes[2]);
    parse_rc = -EIO;
    touch_report();
    assert(!ctx.report_mutex.held && writes[1] == 2);
    parse_rc = 0;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_MOVE_EVENT;
    touch_report();
    assert(state[1].minor == 14);
    data->gesture_data.area[0] = 100;
    data->gesture_data.area[1] = 255;
    touch_report();
    touch_report();
    assert(state[1].minor == 100 && state[1].major == 100);
    data->gesture_id = NO_GESTURE_DETECTED;
    data->gesture_data.area[0] = 0;
    touch_report();
    assert(state[1].minor == 100);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_MOVE_EVENT;
    contacts[0].x_pos = contacts[1].x_pos;
    contacts[0].y_pos = contacts[1].y_pos;
    touch_report(); /* Tied coordinates keep the previous owner. */
    assert(!writes[0] && state[1].minor == 0);
    contacts[1].x_pos++;
    touch_report(); /* New matching slot. */
    assert(state[0].major == 100 && !state[1].major && !state[2].major);
    contacts[0].status = LIFT;
    touch_report(); /* No matching slot. */
    assert(!state[0].active && !state[0].major && ctx.fod_slot == 3);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_UP_EVENT;
    touch_report();
    assert(!key && touching);
    contacts[1].x_pos--;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    touch_report();
    assert(key && state[1].major == 100);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_UP_EVENT;
    touch_report(); /* The selected slot is not the last slot. */
    assert(!key && !state[1].major && !state[1].minor && !writes[2]);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    touch_report();
    control.fod_enabled = false;
    data->gesture_id = NO_GESTURE_DETECTED;
    touch_report(); /* Disable can suppress the final UP frame. */
    assert(!key && !control.fod_finger && !state[1].major && ctx.fod_slot == 3);
    assert(touching && state[1].active && state[2].active);
    control.fod_enabled = true;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    touch_report();
    assert(!touch_free_objects(&control));
    assert(!key && !touching && !state[1].active && !state[2].active);
    control.in_suspend = control.wakeup_gesture_enabled = true;
    for (int disable = 0; disable <= 1; disable++) {
        contacts[1].status = FINGER;
        contacts[2].status = LIFT;
        control.fod_enabled = true;
        data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
        touch_report();
        assert(key && tool && touching && state[1].active);
        control.fod_enabled = !disable;
        data->gesture_id = disable ? NO_GESTURE_DETECTED : GESTURE_TOUCH_AND_HOLD_UP_EVENT;
        if (disable) contacts[1].status = LIFT;
        touch_report(); /* Suspended contacts have no ordinary follow-up frame. */
        assert(!key && !tool && !touching && !control.fod_finger);
        assert(!state[1].active && !state[1].major && !state[1].minor);
        assert(ctx.prev_status[1] == LIFT && !ctx.report_mutex.held);
    }
    control.in_suspend = false;
    before_lock = stop_reporting;
    parses = 0;
    touch_report();
    assert(!parses && !ctx.report_mutex.held);
    ctx.init_touch_ok = true;
    before_lock = unregister_input;
    touch_report();
    assert(!parses && !ctx.report_mutex.held);
    ctx.input_dev = &dev;
    assert(!touch_flush_slots(&control) && !ctx.report_mutex.held);
    ctx.input_dev = &dev;
    assert(!touch_free_objects(&control) && !ctx.report_mutex.held);
    before_lock = NULL;
    ctx.input_dev = &dev;
    assert(!touch_check_input_params());
    ctx.max_objects = 4;
    fail_alloc = true;
    assert(touch_check_input_params() == -ENOMEM);
    assert(ctx.touch_data.object_data == contacts);
    fail_alloc = false;
    ctx.touch_data.object_data = NULL;
    ctx.max_objects = 2;
    assert(touch_check_input_params() == 1 && ctx.touch_data.object_data);
    /* Failed registration after resizing the array but before caching 2 slots. */
    ctx.input_dev = NULL;
    ctx.max_objects = 3;
    fail_alloc = true;
    assert(touch_check_input_params() == -ENOMEM);
    fail_alloc = false;
    assert(touch_check_input_params() == 1 && ctx.touch_data.object_data);
    free(ctx.touch_data.object_data);
    free(ctx.prev_status);
    return 0;
}
"""


if __name__ == "__main__":
    source = build_test(Path(sys.argv[1]))
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / ("input.exe" if os.name == "nt" else "input")
        cc = shlex.split(os.environ.get("HOSTCC", "cc"))
        subprocess.run([*cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-x", "c", "-", "-o", str(exe)],
                       input=source, text=True, check=True)
        subprocess.run([str(exe)], check=True, timeout=10)
    print("K9E width axes, transformed contacts, slot transitions and release tests passed")
