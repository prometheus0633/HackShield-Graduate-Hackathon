package com.hackshield.vericlaim.store;

import com.hackshield.vericlaim.metrics.MetricsService;
import com.hackshield.vericlaim.orchestration.ClaimService;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

/**
 * Replays the journal once the application is up, so the claims list and the review queue survive
 * a restart. Replayed claims are not counted again in the live metrics, whose counters describe the
 * work done since this start.
 */
@Component
public class JournalReplay {

    private static final Logger log = LoggerFactory.getLogger(JournalReplay.class);

    private final ClaimJournal journal;
    private final ClaimService claimService;
    private final MetricsService metrics;

    public JournalReplay(ClaimJournal journal, ClaimService claimService, MetricsService metrics) {
        this.journal = journal;
        this.claimService = claimService;
        this.metrics = metrics;
    }

    @EventListener(ApplicationReadyEvent.class)
    public void replay() {
        if (!journal.enabled()) {
            log.info("Claim journal disabled: claims and reviews are kept in memory only.");
            return;
        }
        // The last submission of a claim id wins; the first-seen order is kept for the list.
        Map<String, ClaimJournal.Entry> latest = new LinkedHashMap<>();
        for (ClaimJournal.Entry entry : journal.submissions()) {
            if (entry.submission() != null && entry.submission().claimId() != null) {
                latest.put(entry.submission().claimId(), entry);
            }
        }
        List<HumanReview> reviews = journal.reviews();
        int restored = metrics.withoutRecording(() -> {
            int count = 0;
            for (ClaimJournal.Entry entry : latest.values()) {
                try {
                    claimService.restore(entry.submission(),
                            entry.claimRoot() == null ? null : Path.of(entry.claimRoot()));
                    count++;
                } catch (RuntimeException e) {
                    log.warn("Could not replay {}: {}", entry.submission().claimId(), e.toString());
                }
            }
            return count;
        });
        reviews.forEach(claimService::restoreReview);
        log.info("Restored {} claim(s) and {} review(s) from {}", restored, reviews.size(),
                journal.location());
    }
}
