package app.incremind.mobile

import android.content.Context
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONObject
import java.text.DateFormat
import java.util.Date

internal class ShareHistoryView(context: Context, onClose: () -> Unit, private val onOpen: (JSONObject) -> Unit) :
    LinearLayout(context) {
    private val records = LinearLayout(context).apply { orientation = VERTICAL }
    private val dates = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT)

    init {
        orientation = VERTICAL
        isClickable = true
        val heading = LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(4), 0, dp(16), 0)
            addView(Button(context, null, android.R.attr.borderlessButtonStyle).apply {
                text = "‹"
                textSize = 28f
                contentDescription = "返回"
                setTextColor(context.getColor(R.color.ink))
                setOnClickListener { onClose() }
            }, LayoutParams(dp(48), dp(56)))
            addView(TextView(context).apply {
                text = "分享记录"
                textSize = 20f
                typeface = Typeface.create("serif", Typeface.BOLD)
                isAccessibilityHeading = true
                setTextColor(context.getColor(R.color.ink))
            })
        }
        addView(heading, LayoutParams(-1, dp(56)))
        addView(ScrollView(context).apply { addView(records) }, LayoutParams(-1, 0, 1f))
        setBackgroundResource(R.color.paper)
    }

    fun populate(items: List<JSONObject>, owner: Device?) {
        records.removeAllViews()
        records.setBackgroundResource(R.color.paper)
        if (items.isEmpty()) {
            records.addView(TextView(context).apply {
                text = "暂无分享记录"
                setTextColor(context.getColor(R.color.ink2))
                setPadding(dp(20), dp(20), dp(20), dp(20))
            })
            return
        }
        items.forEach { item ->
            val state = item.optString("state")
            val metadata = ShareMetadata.read(item)
            val title = metadata.title?.takeIf {
                state == "unassigned" || owner != null && owner.id == item.optString("device") && owner.user == item.optString("user")
            }
            val details = listOfNotNull(
                metadata.createdAtMs?.let { dates.format(Date(it)) },
                if (state == "received") "原件 ${metadata.attachmentCount}" else "附件 ${metadata.attachmentCount}",
            ).joinToString(" · ")
            records.addView(LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(20), dp(12), dp(20), dp(12))
                minimumHeight = dp(60)
                background = selectableBackground()
                isFocusable = true
                contentDescription = listOfNotNull(title, shareStateLabel(state), details).joinToString(" · ")
                setOnClickListener { onOpen(item) }
                addView(View(context).apply {
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                    background = stateDot(state)
                }, LayoutParams(dp(8), dp(8)).apply { marginEnd = dp(14) })
                addView(LinearLayout(context).apply {
                    orientation = VERTICAL
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
                    title?.let { addView(line(it, 16f, R.color.ink)) }
                    addView(line(shareStateLabel(state), if (title == null) 16f else 13f, R.color.ink))
                    addView(line(details, 13f, R.color.ink2))
                }, LayoutParams(0, -2, 1f))
            })
            records.addView(View(context).apply { setBackgroundResource(R.color.line2) }, LayoutParams(-1, dp(1)))
        }
    }

    private fun selectableBackground(): android.graphics.drawable.Drawable? {
        val value = android.util.TypedValue()
        if (!context.theme.resolveAttribute(android.R.attr.selectableItemBackground, value, true)) return null
        return context.getDrawable(value.resourceId)
    }

    private fun stateDot(state: String) = GradientDrawable().apply {
        shape = GradientDrawable.OVAL
        when (state) {
            "received" -> setColor(context.getColor(R.color.ink))
            "unassigned", "pending" -> setStroke(dp(1), context.getColor(R.color.ink2))
            else -> setStroke(dp(2), context.getColor(R.color.red))
        }
    }

    private fun line(value: String, size: Float, color: Int) = TextView(context).apply {
        text = value
        textSize = size
        setTextColor(context.getColor(color))
    }

    private fun dp(value: Int) = (value * resources.displayMetrics.density + 0.5f).toInt()
}
