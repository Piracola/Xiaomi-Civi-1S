#!/usr/bin/env python3
"""Replay isolated K9E controller frames through the actual parser and input code."""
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
    core = path.with_name("synaptics_tcm_core.c").read_text(encoding="utf-8")
    ordered(function(core, "syna_tcm_dispatch_report"),
            "tcm_hcd->report.buffer.buf = &tcm_hcd->in.buf[MESSAGE_HEADER_SIZE]",
            "tcm_hcd->report.id == REPORT_TOUCH", "tcm_hcd->report_touch()")
    ordered(function(core, "syna_tcm_set_cur_value"), "case Touch_Fod_Enable:",
            "fod_enabled = FLAG_FOD_DISABLE", "fod_enabled = FLAG_FOD_ENABLE",
            "touch_set_fod_mode(tcm_hcd, val, fod_enabled,",
            "&p_xiaomi_touch_interfaces->touch_mode[mode][GET_CUR_VALUE]", "if (retval < 0)",
            "return retval;", "queue_work(tcm_hcd->event_wq, &tcm_hcd->fod_work)")
    ordered(function(src, "touch_set_fod_mode"), "mutex_lock(&touch_hcd->report_mutex)",
            "WRITE_ONCE(tcm_hcd->fod_enabled, enabled)", "WRITE_ONCE(*requested, value)",
            "touch_fod_up_event()", "mutex_unlock(&touch_hcd->report_mutex)")
    ordered(function(src, "touch_init"), "touch_hcd->k9e = of_device_is_compatible(",
            '"xiaomi,k9e-spi"', "tcm_hcd->report_touch = touch_report")
    ordered(function(core, "syna_tcm_remove"), "xiaomitouch_unregister_modedata(",
            "syna_tcm_stop_irq(", "cancel_work_sync(&tcm_hcd->helper.work)", "touch_remove(")
    ordered(function(src, "touch_remove"), "report_touch = NULL", "touch_free_objects(",
            "input_unregister_device(", "kfree(touch_hcd)")
    ordered(function(src, "touch_fod_down_event"), "k9e_fod_contact(true)",
            "input_report_key(touch_hcd->input_dev, BTN_INFO, 1)")
    ordered(function(src, "touch_fod_up_event"), "k9e_fod_contact(false)",
            "input_report_key(touch_hcd->input_dev, BTN_INFO, 0)")
    assert src.count("k9e_fod_contact(") == 2
    debug = src[src.index("void touch_fod_test("):src.index("static void touch_fod_down_event(")]
    assert not any(name in debug for name in ("k9e_fod_contact", "touch_fod_down_event",
                                               "touch_fod_up_event", "touch_report("))
    ordered(function(src, "touch_report"), "mutex_lock(&touch_hcd->report_mutex)",
            "touch_parse_report()", "touch_update_fod_slot()", "ABS_MT_POSITION_Y",
            "touch_report_fod_width(idx)", "mutex_unlock(&touch_hcd->report_mutex)")
    ordered(function(src, "touch_early_suspend"), "touch_free_objects(tcm_hcd)")
    ordered(function(core, "syna_tcm_early_suspend"), "touch_early_suspend(tcm_hcd)")
    ordered(function(src, "touch_set_palm_mode"), "mutex_lock(&touch_hcd->report_mutex)",
            "touch_update_palm_locked(false)", "palm_sensor_enable = enabled",
            "mutex_unlock(&touch_hcd->report_mutex)")
    ordered(function(core, "syna_tcm_palm_sensor_write"), "mutex_trylock(&syna_tcm_pm_mutex)",
            "touch_set_palm_mode(", "syna_tcm_palm_area_change_setting(0)",
            "mutex_unlock(&syna_tcm_pm_mutex)")
    ordered(function(src, "touch_set_input_reporting"),
            "WRITE_ONCE(touch_hcd->init_touch_ok, false)", "touch_free_objects(",
            "mutex_lock(&touch_hcd->report_mutex)", "touch_check_input_params()",
            "touch_set_input_dev()", "WRITE_ONCE(touch_hcd->init_touch_ok, !retval",
            "mutex_unlock(&touch_hcd->report_mutex)")
    types = src[src.index("#define TYPE_B_PROTOCOL"):src.index("#define CENTER_X_MONA")]
    functions = ("touch_clear_fod_width", "touch_fod_down_event", "touch_fod_up_event",
                 "touch_update_palm_locked", "touch_set_palm_mode", "touch_release_slots_locked",
                 "touch_set_fod_mode", "touch_free_objects", "touch_early_suspend",
                 "touch_get_report_data", "touch_parse_report", "touch_update_fod_slot",
                 "touch_report_fod_width", "touch_has_fod_report",
                 "touch_report", "touch_set_input_params", "touch_check_input_params",
                 "touch_flush_slots", "touch_remove")
    return (MOCKS + types + "".join(function(src, name) for name in functions)
            + function(core, "syna_tcm_palm_sensor_write") + REPLAY)


MOCKS = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#define WAKEUP_GESTURE 1
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v, x) ((v) = (x))
#define MESSAGE_HEADER_SIZE 4
#define REPORT_TOUCH 0x11
#define FOD_STATUS_INVALID (-1)
#define RELEASE_BUFFER(v) ((void)(v))
#define ceil_div(n,d) (((n) + (d) - 1) / (d))
#define MIN(a,b) min(a,b)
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
struct syna_tcm_buffer { unsigned char *buf; unsigned int buf_size, data_length; };
struct syna_tcm_hcd {
    struct hw *hw_if;
    void (*report_touch)(void);
    struct syna_tcm_buffer in, config;
    struct { unsigned int id; struct syna_tcm_buffer buffer; } report;
    bool in_suspend, in_suspending, in_sleep, wakeup_gesture_enabled;
    bool fod_display_enabled, fod_enabled, fod_finger;
    int finger_unlock_status;
    int palm_sensor_enable, palm_enable_status;
} control = { .hw_if = &hw };
struct input_dev { int slot; } dev;
struct mutex { bool held; };
static struct mutex syna_tcm_pm_mutex;
enum { ABS_MT_WIDTH_MAJOR=0x32, ABS_MT_WIDTH_MINOR, ABS_MT_POSITION_X=0x35,
       ABS_MT_POSITION_Y, BTN_INFO=0x152, BTN_TOUCH, BTN_TOOL_FINGER,
       KEY_GOTO, KEY_WAKEUP, INPUT_MT_DIRECT, MT_TOOL_FINGER };
struct sample { int major, minor, x, y; bool active; } state[3];
static unsigned int writes[3], registered;
static bool key, touching, tool;
static bool fail_alloc;
static void (*before_lock)(void);
static int slots_rc;
static bool contact, check_order = true;
static int requested;
static unsigned int downs, ups, unregistered, info_events;
static struct mutex *report_lock;
static void k9e_fod_contact(bool down)
{
    assert(report_lock->held && down != contact && !unregistered);
    contact = down;
    if (down) downs++;
    else ups++;
}
static void input_unregister_device(struct input_dev *d)
{
    assert(!contact && !key && !report_lock->held && !control.report_touch);
    unregistered++;
}
static void mutex_lock(struct mutex *m)
{
    assert(!m->held);
    if (before_lock) before_lock();
    m->held = true;
}
static void mutex_unlock(struct mutex *m) { assert(m->held); m->held = false; }
static bool mutex_trylock(struct mutex *m)
{
    if (m->held) return false;
    m->held = true;
    return true;
}
static int palm_events, palm_state, palm_commands, palm_error;
static bool palm_service = true;
static int missed_palm;
#define gloab_tcm_hcd (&control)
static int update_palm_sensor_value(int v)
{
    assert(control.palm_sensor_enable && report_lock->held);
    assert(v == control.palm_enable_status);
    /* touch_modes.py exercises the actual service and its notification gate. */
    if (!palm_service) {
        ++missed_palm;
        return -ENODEV;
    }
    if (v == palm_state) return 0;
    ++palm_events;
    palm_state = v;
    return 0;
}
static int syna_tcm_palm_area_change_setting(int v)
{
    assert(!v && !control.in_suspend && !report_lock->held && !control.palm_sensor_enable);
    assert(syna_tcm_pm_mutex.held && !control.in_sleep && !control.in_suspending);
    ++palm_commands;
    return palm_error;
}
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
    if (code == BTN_INFO) {
        if (value && check_order && control.report.buffer.buf[0] == 0x80) assert(contact);
        if (!value) assert(!contact);
        key = value;
        info_events++;
    }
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

/* Same field widths as K9E's touch_set_report_config. Keep the incoming
 * controller frame separate from the parser's mutable object array. */
static unsigned char config[] = {
    TOUCH_GESTURE_ID, 8, TOUCH_GESTURE_DATA, 48, TOUCH_FOREACH_ACTIVE_OBJECT,
    TOUCH_OBJECT_N_INDEX, 4, TOUCH_OBJECT_N_CLASSIFICATION, 4,
    TOUCH_OBJECT_N_X_POSITION, 16, TOUCH_OBJECT_N_Y_POSITION, 16,
    TOUCH_FOREACH_END, TOUCH_END,
};
static unsigned char packet[MESSAGE_HEADER_SIZE + 7 + 3 * 5];
static const struct object_data *frames;
static void pack_frame(void)
{
    struct touch_data *data = &touch_hcd->touch_data;
    unsigned char *payload = packet + MESSAGE_HEADER_SIZE;
    payload[0] = data->gesture_id;
    memcpy(payload + 1, &data->gesture_data, 6);
    for (unsigned int i = 0; i < 3; i++) {
        unsigned char *p = payload + 7 + 5 * i;
        p[0] = i | (frames[i].status << 4);
        p[1] = frames[i].x_pos;
        p[2] = frames[i].x_pos >> 8;
        p[3] = frames[i].y_pos;
        p[4] = frames[i].y_pos >> 8;
    }
    control.report.id = REPORT_TOUCH;
    control.report.buffer = (struct syna_tcm_buffer){payload, 22, 22};
}

static void replay(void)
{
    pack_frame();
    control.report_touch();
}

static void early_blank(void)
{
    before_lock = NULL;
    control.in_suspending = true;
    assert(!touch_free_objects(&control));
}
static void stop_touch(void)
{
    before_lock = NULL;
    touch_hcd->suspend_touch = true;
    assert(!touch_free_objects(&control));
}
static void finish_blank(void)
{
    before_lock = NULL;
    control.in_suspend = true;
    assert(!touch_free_objects(&control));
}

static void check_palm_frames(struct object_data *objects)
{
    assert(!control.palm_sensor_enable && !palm_events);
    objects[1].status = PALM;
    replay();
    assert(!state[1].active && state[0].active && state[2].active && !palm_events);
    objects[1].status = GLOVED_FINGER;
    replay();
    assert(state[1].active && !palm_events);
    assert(!syna_tcm_palm_sensor_write(1) && !palm_commands);

    /* A finger lifted in a higher slot cannot clear a live palm. */
    objects[0].status = PALM;
    objects[2].status = LIFT;
    replay();
    assert(palm_state == 1 && palm_events == 1 && !state[0].active && !state[2].active);
    assert(touching && tool && state[1].active);
    objects[1].status = PALM;
    replay();
    assert(!state[1].active && !touching && !tool && palm_events == 1);
    /* Reverse the slot ordering. No transient clear or duplicate event. */
    objects[0].status = LIFT;
    replay();
    assert(palm_events == 1 && palm_state == 1);
    objects[1].status = GLOVED_FINGER;
    replay();
    assert(palm_events == 2 && !palm_state && state[1].active);
    objects[1].status = PALM;
    replay();
    assert(palm_events == 3 && !state[1].active);
    config[3] = 40;
    replay();
    config[3] = 48;
    assert(palm_events == 3 && palm_state == 1);
    assert(!touch_early_suspend(&control));
    assert(!palm_state && palm_events == 4 && !palm_commands);
    touch_hcd->suspend_touch = false;
    replay();
    assert(palm_state && palm_events == 5);
    control.in_suspend = true;
    assert(!syna_tcm_palm_sensor_write(0));
    assert(!palm_state && palm_events == 6 && !palm_commands && !control.palm_sensor_enable);
    control.in_suspend = false;
    replay();
    assert(!palm_state && palm_events == 6);
    assert(!syna_tcm_palm_sensor_write(1));
    replay();
    palm_error = -EIO;
    assert(syna_tcm_palm_sensor_write(0) == -EIO);
    assert(!palm_state && palm_events == 8 && palm_commands == 1);
    palm_error = 0;
    assert(!syna_tcm_palm_sensor_write(0) && palm_commands == 2 && palm_events == 8);
    assert(!syna_tcm_palm_sensor_write(1));
    palm_service = false;
    replay();
    assert(missed_palm == 1 && !palm_state && control.palm_enable_status);
    palm_service = true;
    replay(); replay(); /* The new service has no cached state. */
    assert(palm_state && palm_events == 9);
    palm_state = 0; /* A second rebind with no subsequent controller frame. */
    assert(!syna_tcm_palm_sensor_write(1) && palm_state && palm_events == 10);
    assert(!syna_tcm_palm_sensor_write(1) && palm_events == 10);
    before_lock = early_blank;
    replay();
    assert(!palm_state && palm_events == 11 && !touching && !tool);
    assert(!syna_tcm_palm_sensor_write(0) && palm_commands == 2);
    control.in_suspending = false;
    control.in_sleep = true;
    assert(!syna_tcm_palm_sensor_write(0) && palm_commands == 2);
    control.in_sleep = false;
    assert(!syna_tcm_palm_sensor_write(1));
    before_lock = stop_touch;
    replay();
    assert(!palm_state && palm_events == 11 && !touching && !tool);
    touch_hcd->suspend_touch = false;
    assert(!syna_tcm_palm_sensor_write(0) && palm_commands == 3);
    objects[0].status = objects[2].status = FINGER;
    objects[1].status = GLOVED_FINGER;
    replay();
    assert(state[0].active && state[1].active && state[2].active);
    assert(!key && !contact && !downs && !ups && !info_events);
}

int main(void)
{
    struct object_data parsed[3] = {0};
    struct object_data contacts[3] = {
        { .status = FINGER, .x_pos = 20, .y_pos = 40 },
        { .status = GLOVED_FINGER, .x_pos = 320, .y_pos = 384 },
        { .status = FINGER, .x_pos = 44, .y_pos = 48 },
    };
    struct touch_hcd ctx = {
        .tcm_hcd = &control, .input_dev = &dev, .init_touch_ok = true, .k9e = true,
        .max_objects = 3, .max_x = 1200, .max_y = 2400,
        .touch_data = { .object_data = parsed, .gesture_data = {
            .x_pos = {64, 1}, .y_pos = {128, 1}, .area = {13, 70},
        } },
    };
    struct touch_data *data = &ctx.touch_data;
    touch_hcd = &ctx;
    report_lock = &ctx.report_mutex;
    frames = contacts;
    control.config = (struct syna_tcm_buffer){config, sizeof(config), sizeof(config)};
    control.in = (struct syna_tcm_buffer){packet, sizeof(packet), sizeof(packet)};
    control.report_touch = touch_report;
    slots_rc = -ENOMEM;
    assert(touch_set_input_params() == -ENOMEM);
    slots_rc = 0;
    assert(!touch_set_input_params() && registered == 15);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay(); /* Disabled: only ordinary contacts and positions. */
    assert(touching && !key && !writes[0] && !writes[1] && !writes[2]);
    assert(state[0].x == 20 && state[1].y == 384 && state[2].x == 44);
    assert(!contact && !downs && !ups);
    check_palm_frames(contacts);
    assert(!touch_set_fod_mode(&control, 1, true, &requested));
    board.x_flip = true;
    replay();
    assert(key && state[1].x == 880 && state[1].minor == 13 && state[1].major == 70);
    assert(!writes[0] && writes[1] == 2 && !writes[2]);
    assert(contact && downs == 1 && !ups);
    config[3] = 40; /* Invalid gesture-data length; the parser returns an error. */
    replay();
    assert(!ctx.report_mutex.held && writes[1] == 2 && downs == 1 && !ups);
    config[3] = 48;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_MOVE_EVENT;
    replay();
    assert(state[1].minor == 14);
    data->gesture_data.area[0] = 100;
    data->gesture_data.area[1] = 255;
    replay();
    replay();
    assert(state[1].minor == 100 && state[1].major == 100);
    data->gesture_id = NO_GESTURE_DETECTED;
    data->gesture_data.area[0] = 0;
    replay();
    assert(state[1].minor == 100);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_MOVE_EVENT;
    contacts[0].x_pos = contacts[1].x_pos;
    contacts[0].y_pos = contacts[1].y_pos;
    replay(); /* Tied coordinates keep the previous owner. */
    assert(!writes[0] && state[1].minor == 0);
    contacts[1].x_pos++;
    replay(); /* New matching slot. */
    assert(state[0].major == 100 && !state[1].major && !state[2].major);
    contacts[0].status = LIFT;
    replay(); /* No matching slot. */
    assert(!state[0].active && !state[0].major && ctx.fod_slot == 3);
    assert(contact && downs == 1 && !ups);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_UP_EVENT;
    replay();
    assert(!key && touching);
    assert(!contact && downs == 1 && ups == 1);
    replay(); /* Repeated UP does not close a second session. */
    assert(!contact && ups == 1);
    contacts[1].x_pos--;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay();
    assert(key && state[1].major == 100);
    replay(); /* Repeated DOWN. */
    control.fod_display_enabled = false; /* icon mode can reset the vendor latch */
    replay();
    assert(contact && downs == 2 && ups == 1);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_UP_EVENT;
    replay(); /* The selected slot is not the last slot. */
    assert(!key && !state[1].major && !state[1].minor && !writes[2]);
    assert(!contact && ups == 2);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay();
    control.fod_enabled = false;
    data->gesture_id = NO_GESTURE_DETECTED;
    replay(); /* Disable can suppress the final UP frame. */
    assert(!key && !control.fod_finger && !state[1].major && ctx.fod_slot == 3);
    assert(!contact && ups == 3);
    assert(touching && state[1].active && state[2].active);
    control.fod_enabled = true;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay();
    assert(!touch_free_objects(&control));
    assert(!key && !touching && !state[1].active && !state[2].active);
    assert(!touch_free_objects(&control) && !contact && ups == 4 && downs == 4);
    assert(!syna_tcm_palm_sensor_write(1));
    const int before_blank = palm_events;
    control.wakeup_gesture_enabled = true;
    contacts[0].status = PALM;
    before_lock = finish_blank;
    replay(); /* A pre-blank DOWN queued behind slot release must stay cancelled. */
    assert(control.in_suspend && !key && !contact && !touching && downs == 4);
    assert(!palm_state && palm_events == before_blank);
    for (int disable = 0; disable <= 1; disable++) {
        contacts[1].status = FINGER;
        contacts[2].status = LIFT;
        control.fod_enabled = true;
        data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
        replay();
        assert(key && tool && touching && state[1].active);
        assert(!palm_state && palm_events == before_blank && !state[0].active);
        data->gesture_id = GESTURE_TOUCH_AND_HOLD_MOVE_EVENT;
        replay();
        assert(key && state[1].active && !palm_state && palm_events == before_blank);
        if (disable) {
            assert(!touch_set_fod_mode(&control, -1, false, &requested));
            assert(!contact && !key && !touching && !tool && !state[1].active);
        }
        data->gesture_id = disable ? NO_GESTURE_DETECTED : GESTURE_TOUCH_AND_HOLD_UP_EVENT;
        if (disable) contacts[1].status = LIFT;
        replay(); /* Suspended contacts have no ordinary follow-up frame. */
        assert(!key && !tool && !touching && !control.fod_finger);
        assert(!state[1].active && !state[1].major && !state[1].minor);
        assert(ctx.prev_status[1] == LIFT && !ctx.report_mutex.held);
    }
    assert(!syna_tcm_palm_sensor_write(0) && !palm_state && palm_events == before_blank);
    contacts[0].status = LIFT;
    control.in_suspend = false;
    unsigned int previous = downs;
    assert(previous == ups && !contact);
    assert(!touch_set_fod_mode(&control, 0, true, &requested));
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay(); /* An unlocked state does not arm a fresh contact. */
    assert(!key && !contact);
    assert(!touch_set_fod_mode(&control, 1, true, &requested));
    unsigned char diagnostic[22];
    pack_frame();
    memcpy(diagnostic, control.report.buffer.buf, sizeof(diagnostic));
    control.report.buffer.buf = diagnostic;
    touch_report(); /* Raw diagnostic replay, even with a stale REPORT_TOUCH ID. */
    assert(!key && !contact && data->gesture_id == NO_GESTURE_DETECTED);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    pack_frame();
    control.report.id = 0;
    touch_report();
    assert(!key && !contact && data->gesture_id == NO_GESTURE_DETECTED);
    config[0] = TOUCH_TIMESTAMP;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay(); /* Config without a gesture field cannot reuse a stale ID. */
    assert(data->gesture_id == NO_GESTURE_DETECTED);
    config[0] = TOUCH_GESTURE_ID;
    unsigned char shifted[] = { TOUCH_TIMESTAMP, 8, TOUCH_GESTURE_ID, 8, TOUCH_END };
    control.config = (struct syna_tcm_buffer){shifted, sizeof(shifted), sizeof(shifted)};
    pack_frame();
    control.report.buffer.buf[1] = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    touch_report(); /* Parsed ID does not match K9E's leading gesture byte. */
    assert(!key && !contact);
    control.config = (struct syna_tcm_buffer){config, sizeof(config), sizeof(config)};
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    pack_frame();
    control.in.buf_size--;
    touch_report(); /* Claimed payload exceeds the controller's advertised buffer. */
    assert(!key && !contact);
    control.in.buf_size++;
    for (unsigned int n = 0; n < 7; n++) {
        data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
        pack_frame();
        control.report.buffer.data_length = n;
        touch_report(); /* Parser pads truncated gesture fields with zeros. */
        assert(!key && !contact);
    }
    assert(downs == previous && ups == previous);
    check_order = ctx.k9e = false; /* The generic TCM binding has no K9E callback. */
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay();
    assert(key && !contact);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_UP_EVENT;
    replay();
    assert(!key && !contact && downs == previous && ups == previous);
    check_order = ctx.k9e = true;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_MOVE_EVENT;
    replay(); /* MOVE alone may refresh the vendor key, never the physical session. */
    assert(!contact && downs == previous);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_UP_EVENT;
    replay();
    assert(!contact && !key && ups == previous);
    contacts[1].status = FINGER;
    contacts[2].status = GLOVED_FINGER;
    data->gesture_data = (struct gesture_data){
        .x_pos = {64, 1}, .y_pos = {128, 1}, .area = {13, 70},
    };
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_MOVE_EVENT;
    replay();
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay();
    assert(contact && downs == previous + 1);
    assert(ctx.fod_slot == 1 && state[1].major == 70);
    unsigned int width_count = writes[1];
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_MOVE_EVENT;
    pack_frame();
    memcpy(diagnostic, control.report.buffer.buf, sizeof(diagnostic));
    control.report.buffer.buf = diagnostic;
    touch_report();
    assert(writes[1] == width_count && contact);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_UP_EVENT;
    pack_frame();
    memcpy(diagnostic, control.report.buffer.buf, sizeof(diagnostic));
    control.report.buffer.buf = diagnostic;
    touch_report();
    assert(contact && ups == previous);
    /* Cancel and re-arm without another input frame or a firmware work item. */
    assert(!touch_set_fod_mode(&control, 100, false, &requested));
    assert(requested == 100 && control.finger_unlock_status == FOD_STATUS_INVALID);
    assert(!touch_set_fod_mode(&control, 1, true, &requested));
    assert(requested == 1 && control.finger_unlock_status == 1);
    assert(!contact && !key && ups == previous + 1 && state[1].active && state[2].active);
    assert(!state[1].major && !state[1].minor && touching);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_UP_EVENT;
    replay(); /* A delayed physical UP cannot close the cancelled contact twice. */
    assert(ups == previous + 1 && !contact);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    pack_frame();
    control.report.buffer.data_length = 7;
    touch_report(); /* A complete gesture may arrive without a normal MT slot. */
    assert(key && contact && downs == previous + 2);
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_UP_EVENT;
    pack_frame();
    control.report.buffer.data_length = 1;
    touch_report(); /* A release needs no area measurement. */
    assert(!key && !contact && ups == previous + 2);
    before_lock = stop_reporting;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    pack_frame();
    data->gesture_id = NO_GESTURE_DETECTED;
    touch_report();
    assert(!data->gesture_id && !ctx.report_mutex.held && !contact);
    ctx.init_touch_ok = true;
    before_lock = unregister_input;
    touch_report();
    assert(!data->gesture_id && !ctx.report_mutex.held && !contact);
    ctx.input_dev = &dev;
    assert(!touch_flush_slots(&control) && !ctx.report_mutex.held && !contact);
    ctx.input_dev = &dev;
    assert(!touch_free_objects(&control) && !ctx.report_mutex.held);
    before_lock = NULL;
    ctx.input_dev = &dev;
    data->gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay();
    assert(contact && key && downs == previous + 3);
    unsigned int missing = info_events;
    before_lock = unregister_input;
    assert(!touch_free_objects(&control) && !contact && ups == previous + 3);
    assert(!ctx.input_dev && info_events == missing);
    before_lock = NULL;
    ctx.input_dev = &dev;
    assert(!touch_check_input_params());
    ctx.max_objects = 4;
    fail_alloc = true;
    assert(touch_check_input_params() == -ENOMEM);
    assert(ctx.touch_data.object_data == parsed);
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
    /* Transfer the allocated buffers to a real remove path. */
    touch_hcd = malloc(sizeof(*touch_hcd));
    assert(touch_hcd);
    *touch_hcd = ctx;
    report_lock = &touch_hcd->report_mutex;
    touch_hcd->input_dev = &dev;
    touch_hcd->touch_data.gesture_id = GESTURE_TOUCH_AND_HOLD_DOWN_EVENT;
    replay();
    assert(contact && key && downs == previous + 4);
    unsigned int before = info_events;
    assert(!touch_remove(&control) && !touch_hcd && !contact && !key);
    assert(info_events == before + 1 && unregistered == 1 && ups == downs);
    assert(!touch_remove(&control) && unregistered == 1 && ups == downs);
    assert(touch_set_fod_mode(&control, 1, true, &requested) == -ENODEV);
    assert(syna_tcm_palm_sensor_write(1) == -ENODEV);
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
    print("K9E frames, palm transitions, FOD contact edges, cancellation, removal and slot tests passed")
