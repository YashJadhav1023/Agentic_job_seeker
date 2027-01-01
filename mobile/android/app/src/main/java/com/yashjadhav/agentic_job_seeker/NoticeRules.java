package com.yashjadhav.agentic_job_seeker;

import java.util.regex.Pattern;

/** The decisions about the notification of the running task. No Android in here, so tool/ can test them. */
public final class NoticeRules {
    /** Nobody may keep a notification longer than this without hearing from the server. */
    static final long LONGEST_MS = 30 * 60 * 1000L;
    /** Android removes it a moment after the time that was asked for, or a little before. */
    private static final long SLACK_MS = 2000L;
    private static final Pattern RUN = Pattern.compile("[A-Za-z0-9][A-Za-z0-9._-]{0,119}");

    private NoticeRules() {}

    /** The id of a task, or null. MainActivity can be opened by other apps, so its extras are not trusted. */
    public static String runId(Object raw) {
        return raw instanceof String && RUN.matcher((String) raw).matches() ? (String) raw : null;
    }

    /** How long it may stay, or 0 when the last news is too old to be shown at all. */
    public static long stayMs(long askedMs) {
        return Math.max(0L, Math.min(LONGEST_MS, askedMs));
    }

    /**
     * Android reports a notification that ended by itself the same way as one that was swiped away.
     * Only a swipe means "not for this task again".
     */
    public static boolean swiped(long nowMs, long endsMs) {
        return nowMs < endsMs - SLACK_MS;
    }

    /** A bar is only drawn for a count the server gave. */
    public static boolean hasCount(int done, int total) {
        return total > 0 && done >= 0 && done <= total;
    }
}
