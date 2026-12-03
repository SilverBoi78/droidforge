package com.example.hello;

import android.app.Activity;
import android.os.Bundle;

/** The one and only screen of the app. */
public class MainActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
    }
}
