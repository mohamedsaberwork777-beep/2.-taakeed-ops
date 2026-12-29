package com.taakeed.ops

import android.app.Application
import com.taakeed.ops.sync.OfflineSyncWorker

class TaakeedApp : Application() {
    override fun onCreate() {
        super.onCreate()
        OfflineSyncWorker.schedule(this)
    }
}
