/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

package org.pixelexperience.wificountry;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.net.wifi.WifiManager;
import android.util.Log;

/** Sets the Wi-Fi country override to US at boot, so the driver offers its 6 GHz channels. */
public class BootReceiver extends BroadcastReceiver {
    private static final String TAG = "WifiCountryOverride";
    private static final String COUNTRY = "US";

    @Override
    public void onReceive(Context context, Intent intent) {
        WifiManager wifi = context.getSystemService(WifiManager.class);
        if (wifi == null) {
            Log.w(TAG, "No Wi-Fi service, country not set");
            return;
        }
        try {
            wifi.setOverrideCountryCode(COUNTRY);
            Log.i(TAG, "Wi-Fi country set to " + COUNTRY + " on " + intent.getAction());
        } catch (RuntimeException e) {
            Log.e(TAG, "Could not set the Wi-Fi country", e);
        }
    }
}
