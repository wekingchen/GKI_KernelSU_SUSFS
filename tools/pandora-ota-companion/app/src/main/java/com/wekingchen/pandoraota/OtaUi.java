package com.wekingchen.pandoraota;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.Gravity;
import android.widget.Button;
import android.widget.TextView;

final class OtaUi {
    static final int TOUCH = 48;
    static final int PRIMARY = 56;
    static final int ROW = 64;
    static final int PAGE_INSET = 18;
    static final int CARD_RADIUS = 24;
    static final int BUTTON_RADIUS = 16;
    static final int BLUE = Color.rgb(35, 105, 230);
    static final int PALE_BLUE = Color.rgb(233, 241, 255);
    static final int MUTED = Color.rgb(82, 96, 118);

    private OtaUi() {}

    static int dp(Context context, int value) {
        return Math.round(value * context.getResources().getDisplayMetrics().density);
    }

    static Button button(Context context, String title, boolean primary) {
        Button button = new Button(context);
        button.setText(title);
        button.setAllCaps(false);
        button.setTextSize(14);
        button.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        button.setGravity(Gravity.CENTER);
        button.setStateListAnimator(null);
        int height = dp(context, primary ? PRIMARY : TOUCH);
        button.setMinimumHeight(height);
        button.setMinHeight(height);
        button.setMinimumWidth(dp(context, TOUCH));
        button.setMinWidth(dp(context, TOUCH));
        button.setBackground(ripple(context, primary ? BLUE : PALE_BLUE,
                primary ? 0x36ffffff : 0x263569e6));
        button.setTextColor(actionText(primary ? Color.WHITE : BLUE));
        button.setPadding(dp(context, 14), dp(context, 8), dp(context, 14), dp(context, 8));
        return button;
    }

    static ColorStateList actionText(int enabled) {
        return new ColorStateList(new int[][]{new int[]{-android.R.attr.state_enabled}, new int[0]},
                new int[]{(enabled == Color.WHITE ? 0xffe3ebfa : MUTED), enabled});
    }

    static void textAction(TextView view, int color) {
        Context context = view.getContext();
        view.setGravity(Gravity.CENTER_VERTICAL);
        view.setTextColor(actionText(color));
        view.setMinHeight(dp(context, TOUCH));
        view.setMinWidth(dp(context, TOUCH));
        view.setPadding(dp(context, 10), dp(context, 6), dp(context, 10), dp(context, 6));
        view.setBackground(ripple(context, Color.TRANSPARENT, 0x263569e6));
        view.setFocusable(true);
    }

    private static RippleDrawable ripple(Context context, int fill, int pressed) {
        GradientDrawable surface = new GradientDrawable();
        surface.setCornerRadius(dp(context, BUTTON_RADIUS));
        surface.setColor(new ColorStateList(
                new int[][]{new int[]{-android.R.attr.state_enabled}, new int[0]},
                new int[]{fill == BLUE ? 0xff647d9f : fill, fill}));
        GradientDrawable mask = new GradientDrawable();
        mask.setCornerRadius(dp(context, BUTTON_RADIUS));
        mask.setColor(Color.WHITE);
        return new RippleDrawable(ColorStateList.valueOf(pressed), surface, mask);
    }
}
