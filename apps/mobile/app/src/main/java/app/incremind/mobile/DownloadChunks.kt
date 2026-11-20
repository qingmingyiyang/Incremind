package app.incremind.mobile

import java.io.OutputStream
import java.util.Base64

internal const val MAX_ANDROID_DOWNLOAD_BYTES = 64 * 1024 * 1024L
internal const val MAX_ENCODED_DOWNLOAD_CHUNK = 512 * 1024

internal class DownloadChunks(private val output: OutputStream, private val total: Long) {
    private var written = 0L
    private var nextIndex = 0

    init {
        require(total in 0..MAX_ANDROID_DOWNLOAD_BYTES) { "download_size_invalid" }
    }

    fun append(index: Int, encoded: String) {
        require(index == nextIndex && encoded.length in 1..MAX_ENCODED_DOWNLOAD_CHUNK) { "download_chunk_invalid" }
        val bytes = Base64.getDecoder().decode(encoded)
        require(bytes.isNotEmpty() && bytes.size <= total - written) { "download_size_mismatch" }
        output.write(bytes)
        written += bytes.size
        nextIndex++
    }

    fun complete() {
        require(written == total) { "download_size_mismatch" }
        output.flush()
    }
}
