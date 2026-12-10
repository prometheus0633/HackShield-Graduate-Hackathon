package com.hackshield.vericlaim.evaluation;

import java.util.List;

/**
 * One case, expected against actual. This is the table that goes in the report. An expected value
 * that is null was not scored, and its match flag is then true.
 */
public record CaseOutcome(
        String claimId,
        String expectedDecision,
        String actualDecision,
        boolean decisionMatches,
        String expectedRoute,
        String actualRoute,
        boolean routeMatches,
        String expectedFraudRisk,
        String actualFraudRisk,
        boolean fraudRiskMatches,
        List<String> requiredCitations,
        List<String> actualCitations,
        List<String> missingRequiredCitations,
        boolean citationsSatisfied,
        boolean allCitationsResolve,
        double fraudScore,
        List<String> fraudSignals,
        Integer eligibleAmountEur,
        Integer expectedEligibleAmountEur,
        boolean eligibleAmountMatches,
        double confidence,
        List<String> errorStates,
        long latencyMs,
        double estimatedCostEur,
        int evidenceCount,
        String consistencyStatus) {

    public boolean fullyCorrect() {
        return decisionMatches && routeMatches && fraudRiskMatches && citationsSatisfied
                && allCitationsResolve && eligibleAmountMatches;
    }
}
