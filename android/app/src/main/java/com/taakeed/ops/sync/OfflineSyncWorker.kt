package com.taakeed.ops.sync
import android.content.Context
import androidx.work.*
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import com.taakeed.ops.data.local.TaakeedDatabase
import com.taakeed.ops.data.remote.*
import java.util.concurrent.TimeUnit

class OfflineSyncWorker(appContext: Context, params: WorkerParameters, private val db: TaakeedDatabase, private val api: TaakeedApi) : CoroutineWorker(appContext, params) {
    override suspend fun doWork(): Result {
        val pending = db.dao().getPendingMutations()
        if (pending.isEmpty()) return Result.success()
        val gson = Gson()
        val mapType = object : TypeToken<Map<String, Any>>() {}.type
        return try {
            for ((wsId, mutations) in pending.groupBy { it.workspaceId }) {
                val resp = api.flushOfflineBatch(wsId, OfflineBatchRequest(mutations.map { OfflineMutationDto(it.mutationId, it.orderId, it.expectedVersion, gson.fromJson(it.updatesJson, mapType)) }))
                val done = resp.applied.map { it.mutation_id }
                if (done.isNotEmpty()) db.dao().deleteMutations(done)
            }
            Result.success()
        } catch (_: Exception) { Result.retry() }
    }
    companion object {
        fun schedule(context: Context) {
            val req = OneTimeWorkRequestBuilder<OfflineSyncWorker>()
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS).build()
            WorkManager.getInstance(context).enqueueUniqueWork("taakeed_offline_sync", ExistingWorkPolicy.REPLACE, req)
        }
    }
}
