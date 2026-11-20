package app.incremind.mobile

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.util.Base64

class DownloadChunksTest {
    @Test
    fun writesChunksInOrderAtTheEncodedLimit() {
        val first = ByteArray(MAX_ENCODED_DOWNLOAD_CHUNK / 4 * 3) { (it % 251).toByte() }
        val tail = byteArrayOf(1, 2, 3, -1)
        val output = ByteArrayOutputStream()
        val chunks = DownloadChunks(output, first.size.toLong() + tail.size)
        chunks.append(0, Base64.getEncoder().encodeToString(first))
        chunks.append(1, Base64.getEncoder().encodeToString(tail))
        chunks.complete()
        assertArrayEquals(first + tail, output.toByteArray())
    }

    @Test
    fun rejectsWrongOrderIncompleteAndOversizedDownloads() {
        val output = ByteArrayOutputStream()
        val chunks = DownloadChunks(output, 1)
        assertThrows(IllegalArgumentException::class.java) { chunks.append(1, "AQ==") }
        assertThrows(IllegalArgumentException::class.java) { chunks.append(0, "A".repeat(MAX_ENCODED_DOWNLOAD_CHUNK + 1)) }
        assertThrows(IllegalArgumentException::class.java) { chunks.append(0, "AQI=") }
        assertThrows(IllegalArgumentException::class.java) { chunks.complete() }
        assertThrows(IllegalArgumentException::class.java) { DownloadChunks(output, MAX_ANDROID_DOWNLOAD_BYTES + 1) }
        chunks.append(0, "AQ==")
        chunks.complete()
        assertArrayEquals(byteArrayOf(1), output.toByteArray())
    }
}
