package app.incremind.mobile

import org.json.JSONArray
import org.json.JSONObject

internal data class ShareMetadata(val title: String?, val createdAtMs: Long?, val attachmentCount: Int) {
    fun writeTo(row: JSONObject) = row.apply {
        remove("title")
        remove("created_at_ms")
        if (title != null) put("title", title)
        if (createdAtMs != null) put("created_at_ms", createdAtMs)
        put("attachment_count", attachmentCount)
    }

    companion object {
        fun staged(text: String, files: JSONArray, createdAtMs: Long?): ShareMetadata {
            val summary = text.trim()
            val title = if (summary.isNotEmpty()) {
                summary.substring(0, summary.offsetByCodePoints(0, minOf(40, summary.codePointCount(0, summary.length))))
            } else files.optJSONObject(0)?.optString("name")?.takeIf(String::isNotBlank)
            return ShareMetadata(title, createdAtMs, files.length())
        }

        fun read(row: JSONObject): ShareMetadata {
            val files = row.optJSONArray("files") ?: JSONArray()
            val createdAt = row.optLong("created_at_ms", 0).takeIf { it > 0 }
            val received = row.optString("state") == "received"
            if (received) {
                val count = row.optInt("attachment_count", row.optJSONArray("receipts")?.length() ?: 0)
                return ShareMetadata(null, createdAt, count)
            }
            val legacy = staged(row.optString("text"), files, createdAt)
            return ShareMetadata(row.optString("title").takeIf(String::isNotBlank) ?: legacy.title,
                createdAt, row.optInt("attachment_count", legacy.attachmentCount))
        }
    }
}
