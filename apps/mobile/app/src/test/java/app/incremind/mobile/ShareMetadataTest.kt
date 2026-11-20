package app.incremind.mobile

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class ShareMetadataTest {
    @Test
    fun roundTripsTimestampAndTitleAndClearsReceivedText() {
        val text = "😀".repeat(39) + "记忆"
        val files = JSONArray().put(JSONObject().put("name", "附件.txt"))
        val metadata = ShareMetadata.staged(text, files, 123456789L)
        assertEquals("😀".repeat(39) + "记", metadata.title)
        val pending = metadata.writeTo(JSONObject().put("state", "pending").put("text", text).put("files", files))
        assertEquals(metadata, ShareMetadata.read(JSONObject(pending.toString())))

        val clean = metadata.copy(title = null, attachmentCount = 2).writeTo(JSONObject().put("state", "received"))
        assertFalse(clean.has("title"))
        assertFalse(clean.has("text"))
        assertFalse(clean.has("files"))
        assertEquals(ShareMetadata(null, 123456789L, 2), ShareMetadata.read(JSONObject(clean.toString())))
    }

    @Test
    fun readsExistingRowsWithoutWrittenTitlesAndTimestamps() {
        val oldPending = JSONObject("""{"state":"pending","text":"","files":[{"name":"文稿.pdf"}]}""")
        val oldReceived = JSONObject("""{"state":"received","receipts":["/first","/second"]}""")
        assertEquals(ShareMetadata("文稿.pdf", null, 1), ShareMetadata.read(oldPending))
        val received = ShareMetadata.read(oldReceived)
        assertNull(received.title)
        assertNull(received.createdAtMs)
        assertEquals(2, received.attachmentCount)
    }
}
