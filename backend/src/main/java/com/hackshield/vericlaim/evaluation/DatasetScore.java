package com.hackshield.vericlaim.evaluation;

import java.util.List;
import java.util.Map;

/**
 * The scores of one dataset. The held-out set is reported through this record, apart from the
 * development set, so a reader never confuses the two figures.
 *
 * @param misses the cases that are not fully correct, each with what went wrong
 */
public record DatasetScore(
        String dataset,
        String description,
        int caseCount,
        double decisionAccuracy,
        double routeAccuracy,
        double fraudRiskAccuracy,
        double eligibleAmountAccuracy,
        double fullyCorrectRate,
        double requiredCitationCoverage,
        double citationResolutionRate,
        ConfusionMatrix fraudConfusionMatrix,
        double fraudPrecision,
        double fraudRecall,
        double fraudF1,
        Map<String, Double> fraudScoreByCase,
        List<String> falsePositives,
        List<String> falseNegatives,
        List<String> misses,
        List<CaseOutcome> cases) {
}
