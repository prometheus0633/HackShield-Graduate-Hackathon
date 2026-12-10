package com.hackshield.vericlaim;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.CoverageDecision;
import com.hackshield.vericlaim.store.ClaimJournal;
import com.hackshield.vericlaim.store.HumanReview;
import com.hackshield.vericlaim.store.SyntheticCaseRepository;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.time.OffsetDateTime;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

@SpringBootTest
class ClaimJournalTest {

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private SyntheticCaseRepository cases;

    @TempDir
    Path dir;

    @Test
    @DisplayName("Submissions and reviews written to the journal read back intact, a torn line is skipped")
    void roundTripsAndSurvivesATornLine() throws Exception {
        VeriClaimProperties properties = new VeriClaimProperties();
        properties.getStore().setDir(dir.toString());
        ClaimJournal journal = new ClaimJournal(properties, objectMapper);

        var submission = cases.findClaim("CLM-SYN-001").orElseThrow();
        journal.recordSubmission(submission, cases.syntheticDir());
        journal.recordReview(new HumanReview("CLM-SYN-001", CoverageDecision.COVERED, 1550, "reviewer-1",
                "Devis conforme.", OffsetDateTime.parse("2026-12-10T10:00:00Z"),
                CoverageDecision.COVERED, true));
        // A crash in the middle of a write leaves a partial last line.
        Files.writeString(dir.resolve("claims.jsonl"), "{\"claim_root\":\"/x\",\"submis",
                StandardCharsets.UTF_8, StandardOpenOption.APPEND);

        ClaimJournal reopened = new ClaimJournal(properties, objectMapper);
        assertThat(reopened.submissions()).hasSize(1);
        assertThat(reopened.submissions().get(0).submission().claimId()).isEqualTo("CLM-SYN-001");
        assertThat(reopened.submissions().get(0).submission().estimatedAmountEur())
                .isEqualTo(submission.estimatedAmountEur());
        assertThat(reopened.submissions().get(0).claimRoot()).isEqualTo(cases.syntheticDir().toString());
        assertThat(reopened.reviews()).singleElement().satisfies(review -> {
            assertThat(review.humanDecision()).isEqualTo(CoverageDecision.COVERED);
            assertThat(review.approvedAmountEur()).isEqualTo(1550);
        });
    }

    @Test
    @DisplayName("Persistence is off when the directory is 'none', and nothing is written")
    void disabledWritesNothing() throws Exception {
        VeriClaimProperties properties = new VeriClaimProperties();
        properties.getStore().setDir("none");
        ClaimJournal journal = new ClaimJournal(properties, objectMapper);

        journal.recordSubmission(cases.findClaim("CLM-SYN-001").orElseThrow(), cases.syntheticDir());
        assertThat(journal.enabled()).isFalse();
        assertThat(journal.submissions()).isEmpty();
        try (var files = Files.list(dir)) {
            assertThat(files).isEmpty();
        }
    }
}
