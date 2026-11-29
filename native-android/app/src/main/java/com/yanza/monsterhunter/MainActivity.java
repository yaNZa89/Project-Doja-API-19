package com.yanza.monsterhunter;

import android.app.Activity;
import android.opengl.GLSurfaceView;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.WindowManager;

public final class MainActivity extends Activity {
    private GLSurfaceView surface;
    private HunterRenderer renderer;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        surface = new GLSurfaceView(this);
        surface.setEGLContextClientVersion(2);
        renderer = new HunterRenderer(getAssets());
        surface.setRenderer(renderer);
        surface.setRenderMode(GLSurfaceView.RENDERMODE_CONTINUOUSLY);
        setContentView(surface);
    }

    @Override public boolean onKeyDown(int keyCode, KeyEvent event) {
        switch (keyCode) {
            case KeyEvent.KEYCODE_DPAD_LEFT: renderer.key(HunterRenderer.LEFT, true); return true;
            case KeyEvent.KEYCODE_DPAD_RIGHT: renderer.key(HunterRenderer.RIGHT, true); return true;
            case KeyEvent.KEYCODE_DPAD_UP: renderer.key(HunterRenderer.UP, true); return true;
            case KeyEvent.KEYCODE_DPAD_DOWN: renderer.key(HunterRenderer.DOWN, true); return true;
            case KeyEvent.KEYCODE_DPAD_CENTER:
            case KeyEvent.KEYCODE_ENTER: renderer.key(HunterRenderer.CONFIRM, true); return true;
            case KeyEvent.KEYCODE_SOFT_LEFT: renderer.key(HunterRenderer.SOFT_LEFT, true); return true;
            case KeyEvent.KEYCODE_SOFT_RIGHT: renderer.key(HunterRenderer.SOFT_RIGHT, true); return true;
            case KeyEvent.KEYCODE_BACK: renderer.key(HunterRenderer.BACK, true); return true;
            default: return super.onKeyDown(keyCode, event);
        }
    }

    @Override public boolean onKeyUp(int keyCode, KeyEvent event) {
        switch (keyCode) {
            case KeyEvent.KEYCODE_DPAD_LEFT: renderer.key(HunterRenderer.LEFT, false); return true;
            case KeyEvent.KEYCODE_DPAD_RIGHT: renderer.key(HunterRenderer.RIGHT, false); return true;
            case KeyEvent.KEYCODE_DPAD_UP: renderer.key(HunterRenderer.UP, false); return true;
            case KeyEvent.KEYCODE_DPAD_DOWN: renderer.key(HunterRenderer.DOWN, false); return true;
            case KeyEvent.KEYCODE_DPAD_CENTER:
            case KeyEvent.KEYCODE_ENTER: renderer.key(HunterRenderer.CONFIRM, false); return true;
            case KeyEvent.KEYCODE_SOFT_LEFT: renderer.key(HunterRenderer.SOFT_LEFT, false); return true;
            case KeyEvent.KEYCODE_SOFT_RIGHT: renderer.key(HunterRenderer.SOFT_RIGHT, false); return true;
            case KeyEvent.KEYCODE_BACK: renderer.key(HunterRenderer.BACK, false); return true;
            default: return super.onKeyUp(keyCode, event);
        }
    }

    @Override protected void onPause() { super.onPause(); if (surface != null) surface.onPause(); }
    @Override protected void onResume() { super.onResume(); if (surface != null) surface.onResume(); }
}
