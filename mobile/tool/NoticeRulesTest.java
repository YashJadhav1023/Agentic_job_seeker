package com.yashjadhav.agentic_job_seeker;

public final class NoticeRulesTest {
    static void require(boolean ok) { if (!ok) throw new AssertionError(); }

    public static void main(String[] args) {
        String run = "apply-linkedin-20270101-090000-ab12";
        require(run.equals(NoticeRules.runId(run)));
        for (Object wrong : new Object[] {null, 7, "", "../settings", "a b", "a/b", "a?stop=1", "-a", "a\n", "a".repeat(121)}) {
            require(NoticeRules.runId(wrong) == null);
        }
        require(NoticeRules.stayMs(-5) == 0);
        require(NoticeRules.stayMs(600_000) == 600_000);
        require(NoticeRules.stayMs(Long.MAX_VALUE) == NoticeRules.LONGEST_MS);
        // Swiped away at once, or a minute before the end: the owner did it.
        require(NoticeRules.swiped(1_000, 601_000));
        require(NoticeRules.swiped(541_000, 601_000));
        // At its end, a moment before or much later: Android did it, and it may come back.
        require(!NoticeRules.swiped(601_000, 601_000));
        require(!NoticeRules.swiped(600_500, 601_000));
        require(!NoticeRules.swiped(900_000, 601_000));
        require(NoticeRules.hasCount(0, 4) && NoticeRules.hasCount(4, 4));
        require(!NoticeRules.hasCount(-1, 0) && !NoticeRules.hasCount(0, 0) && !NoticeRules.hasCount(5, 4));
    }
}
