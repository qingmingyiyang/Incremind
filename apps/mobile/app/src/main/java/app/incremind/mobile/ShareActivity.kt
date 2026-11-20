package app.incremind.mobile

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.res.ResourcesCompat
import java.util.concurrent.Executors

internal const val SHARE_OPEN_WORKBENCH_ACTION = "app.incremind.mobile.OPEN_WORKBENCH"

class ShareActivity : ComponentActivity() {
    private val handler = Handler(Looper.getMainLooper())
    private val close = Runnable { finish() }
    private lateinit var panel: LinearLayout
    private lateinit var status: TextView
    private lateinit var action: Button
    private var afterPermission: (() -> Unit)? = null
    private val notifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        afterPermission?.invoke()
        afterPermission = null
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (intent.action !in setOf(Intent.ACTION_SEND, Intent.ACTION_SEND_MULTIPLE) || savedInstanceState != null) {
            finish()
            return
        }
        setFinishOnTouchOutside(false)
        val inset = (20 * resources.displayMetrics.density).toInt()
        panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(inset, inset, inset, inset)
        }
        status = TextView(this).apply {
            text = "正在保存分享"
            textSize = 16f
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        action = Button(this, null, android.R.attr.borderlessButtonStyle).apply {
            isAllCaps = false
            visibility = View.GONE
        }
        panel.addView(status)
        panel.addView(action, LinearLayout.LayoutParams(-2, -2).apply { gravity = Gravity.END })
        setContentView(panel)
        repaint()
        val incoming = intent
        staging.execute {
            val owner = verifiedShareOwner(this, runCatching { Enrollment(this).current() }.getOrNull())
            if (owner == null) {
                runOnUiThread { if (!isFinishing && !isDestroyed) withNotificationPermission { forwardShare(incoming) } }
                return@execute
            }
            val saved = runCatching { ShareQueue(this).stage(incoming, owner) }
            runOnUiThread {
                if (!isFinishing && !isDestroyed) {
                    if (saved.isSuccess) {
                        status.text = "已加入 · 收件箱"
                        action.text = "打开"
                        action.visibility = View.VISIBLE
                        action.setOnClickListener { openWorkbench() }
                        withNotificationPermission { handler.postDelayed(close, 1500) }
                    } else {
                        status.text = shareInputMessage(saved.exceptionOrNull())
                        action.text = "关闭"
                        action.visibility = View.VISIBLE
                        action.setOnClickListener { finish() }
                    }
                }
            }
        }
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        ResourcesCompat.ThemeCompat.rebase(theme)
        super.onConfigurationChanged(newConfig)
        if (::panel.isInitialized) repaint()
    }

    private fun repaint() {
        window.setBackgroundDrawableResource(R.drawable.warm_paper_dialog)
        status.setTextColor(getColor(R.color.ink))
        action.setTextColor(getColor(R.color.red))
    }

    private fun withNotificationPermission(after: () -> Unit) {
        if (Build.VERSION.SDK_INT < 33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) {
            after()
            return
        }
        val attempts = getSharedPreferences("share-prompts", MODE_PRIVATE)
        if (attempts.getBoolean("notifications-asked", false)) {
            after()
            return
        }
        attempts.edit().putBoolean("notifications-asked", true).apply()
        afterPermission = after
        notifications.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    @Suppress("DEPRECATION")
    private fun forwardShare(incoming: Intent) {
        val forwarded = workbenchIntent().setAction(incoming.action).setType(incoming.type)
            .addFlags(incoming.flags and Intent.FLAG_GRANT_READ_URI_PERMISSION)
            .putExtra(Intent.EXTRA_TEXT, incoming.getCharSequenceExtra(Intent.EXTRA_TEXT))
        forwarded.clipData = incoming.clipData
        if (incoming.action == Intent.ACTION_SEND_MULTIPLE) {
            forwarded.putParcelableArrayListExtra(Intent.EXTRA_STREAM, incoming.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM))
        } else forwarded.putExtra(Intent.EXTRA_STREAM, incoming.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))
        startActivity(forwarded)
        finish()
    }

    private fun openWorkbench() {
        startActivity(workbenchIntent().setAction(SHARE_OPEN_WORKBENCH_ACTION))
        finish()
    }

    private fun workbenchIntent() = Intent(this, MainActivity::class.java)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)

    override fun onDestroy() {
        afterPermission = null
        handler.removeCallbacks(close)
        super.onDestroy()
    }

    companion object {
        private val staging = Executors.newSingleThreadExecutor()
    }
}
