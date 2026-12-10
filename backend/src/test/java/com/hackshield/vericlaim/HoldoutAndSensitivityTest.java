package com.hackshield.vericlaim;

import static org.assertj.core.api.Assertions.assertThat;

import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.evaluation.CaseOutcome;
import com.hackshield.vericlaim.evaluation.EvaluationReport;
import com.hackshield.vericlaim.evaluation.EvaluationService;
import com.hackshield.vericlaim.metrics.MetricsService;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/**
 * The eight held-out cases of data/holdout-dataset and the weight-sensitivity sweep.
 *
 * <p>The held-out expectations were committed before the first run (see
 * results/holdout-first-run.json, 6/8 on that blind run). Two bugs it exposed were then fixed, so
 * this suite now guards those fixes; it is no longer a blind measurement, and the report says so.
 */
@SpringBootTest
class HoldoutAndSensitivityTest {

    @Autowired
    private EvaluationService evaluationService;

    @Autowired
    private ClaimService claimService;

    @Autowired
    private MetricsService metrics;

    @Test
    @DisplayName("The held-out set is scored apart, and every case now matches its expectation")
    void holdoutIsScoredApart() {
        EvaluationReport report = evaluationService.run(false);

        assertThat(report.caseCount()).isEqualTo(4);
        assertThat(report.holdout().caseCount()).isEqualTo(8);
        assertThat(report.holdout().misses()).isEmpty();
        assertThat(report.holdout().citationResolutionRate()).isEqualTo(1.0);
        assertThat(report.holdout().cases()).extracting(CaseOutcome::claimId)
                .allMatch(id -> id.startsWith("CLM-HOLD-"));
    }

    @Test
    @DisplayName("A guarantee the contract wording does not govern (theft) goes to a human, unscored")
    void theftIsNotDecidedAutomatically() {
        ClaimDecision decision = holdout("CLM-HOLD-005");

        assertThat(decision.decision().value()).isEqualTo("undetermined");
        assertThat(decision.route().value()).isEqualTo("human_review");
        assertThat(decision.fraudRisk().value()).isEqualTo("unknown");
        assertThat(decision.explanation()).doesNotContain("Collision");
    }

    @Test
    @DisplayName("An incident outside the policy period is refused without feeding the fraud score")
    void outOfPeriodIsNotAFraudSignal() {
        ClaimDecision decision = holdout("CLM-HOLD-002");

        assertThat(decision.decision().value()).isEqualTo("not_covered");
        assertThat(decision.fraudRisk().value()).isEqualTo("low");
        assertThat(decision.citations()).contains("C-01");
    }

    @Test
    @DisplayName("The sensitivity sweep re-runs every case without counting them as processed claims")
    void sensitivitySweepIsSilent() {
        EvaluationReport report = evaluationService.run(false);
        long processedAfterEvaluation = metrics.snapshot().claimsProcessed();

        assertThat(report.sensitivity().runs()).isEqualTo(18);
        assertThat(report.sensitivity().casesPerRun()).isEqualTo(12);
        assertThat(report.sensitivity().margins()).hasSize(12);
        // The snapshot after the run counts the 4 + 8 real runs, not the sweep's 18 x 12 re-runs.
        assertThat(processedAfterEvaluation).isEqualTo(12);
    }

    private ClaimDecision holdout(String claimId) {
        List<ProcessedClaim> processed = claimService.runHoldoutCases();
        return processed.stream().filter(p -> claimId.equals(p.claimId())).findFirst()
                .orElseThrow().decision();
    }
}
