package org.gamectl;

import android.os.Build;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.InputEvent;
import android.view.MotionEvent;
import java.io.File;
import java.io.FileOutputStream;
import java.lang.reflect.Method;

/** One horizontal pinch per process; shell identity supplies input injection permission. */
public final class Pinch {
    private final Object input;
    private final Method inject;
    private final MotionEvent.PointerProperties[] properties = new MotionEvent.PointerProperties[2];
    private final MotionEvent.PointerCoords[] coordinates = new MotionEvent.PointerCoords[2];
    private long downTime;
    private int activePointers;

    private Pinch() throws Exception {
        Class<?> manager = Class.forName(Build.VERSION.SDK_INT >= 34
                ? "android.hardware.input.InputManagerGlobal" : "android.hardware.input.InputManager");
        input = manager.getMethod("getInstance").invoke(null);
        inject = manager.getMethod("injectInputEvent", InputEvent.class, int.class);
        for (int i = 0; i < 2; i++) {
            properties[i] = new MotionEvent.PointerProperties();
            properties[i].id = i;
            properties[i].toolType = MotionEvent.TOOL_TYPE_FINGER;
            coordinates[i] = new MotionEvent.PointerCoords();
            coordinates[i].pressure = 1;
            coordinates[i].size = 1;
        }
    }

    private void positions(float x, float y, float distance) {
        coordinates[0].x = x - distance / 2;
        coordinates[1].x = x + distance / 2;
        coordinates[0].y = coordinates[1].y = y;
    }

    private void send(int action, int count) throws Exception {
        MotionEvent event = MotionEvent.obtain(downTime, SystemClock.uptimeMillis(), action, count,
                properties, coordinates, 0, 0, 1, 1, 0, 0, InputDevice.SOURCE_TOUCHSCREEN, 0);
        try {
            // WAIT_FOR_FINISH preserves event order and reports rejected injection.
            if (!Boolean.TRUE.equals(inject.invoke(input, event, 2))) {
                throw new IllegalStateException("Touch injection rejected");
            }
        } finally {
            event.recycle();
        }
    }

    private void pinch(String path, float x, float y, float start, float end, int duration) throws Exception {
        File cancelled = new File(path + ".cancel");
        boolean released = false;
        try {
            if (cancelled.exists()) throw new InterruptedException("Cancelled before touch down");
            positions(x, y, start);
            downTime = SystemClock.uptimeMillis();
            activePointers = 1;
            send(MotionEvent.ACTION_DOWN, 1);
            activePointers = 2;
            send(MotionEvent.ACTION_POINTER_DOWN | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT), 2);
            long moveStart = SystemClock.uptimeMillis();
            while (true) {
                if (cancelled.exists()) throw new InterruptedException("Cancelled");
                float fraction = Math.min(1f, (SystemClock.uptimeMillis() - moveStart) / (float) duration);
                positions(x, y, start + (end - start) * fraction);
                send(MotionEvent.ACTION_MOVE, 2);
                if (fraction >= 1) break;
                SystemClock.sleep(Math.min(16, duration));
            }
            send(MotionEvent.ACTION_POINTER_UP | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT), 2);
            activePointers = 1;
            send(MotionEvent.ACTION_UP, 1);
            activePointers = 0;
            released = true;
        } finally {
            if (activePointers > 0) {
                send(MotionEvent.ACTION_CANCEL, activePointers);
                activePointers = 0;
                released = true;
            }
            if (cancelled.exists() && released) {
                try (FileOutputStream marker = new FileOutputStream(path + ".released")) {
                    marker.write(1);
                }
            }
        }
    }

    private static void cancel(String path) throws Exception {
        File request = new File(path + ".cancel");
        request.createNewFile();
        File released = new File(path + ".released");
        long deadline = SystemClock.uptimeMillis() + 500;
        while (SystemClock.uptimeMillis() < deadline) {
            if (released.exists()) {
                released.delete();
                request.delete();
                System.out.println("PINCH_RELEASED");
                return;
            }
            SystemClock.sleep(10);
        }
        // Leave the request in place so a delayed start cannot inject a new touch.
        System.out.println("PINCH_CANCEL_REQUESTED");
    }

    public static void main(String[] args) {
        try {
            if (args.length == 2 && args[0].equals("cancel")) {
                cancel(args[1]);
            } else if (args.length == 7 && args[0].equals("pinch")) {
                int duration = Integer.parseInt(args[6]);
                if (duration <= 0) throw new IllegalArgumentException("duration must be positive");
                new Pinch().pinch(args[1], Float.parseFloat(args[2]), Float.parseFloat(args[3]),
                        Float.parseFloat(args[4]), Float.parseFloat(args[5]), duration);
                System.out.println("PINCH_OK");
            } else {
                throw new IllegalArgumentException("Expected pinch TOKEN X Y START END DURATION or cancel TOKEN");
            }
            System.exit(0);
        } catch (Exception error) {
            error.printStackTrace(System.err);
            System.exit(1);
        }
    }
}
