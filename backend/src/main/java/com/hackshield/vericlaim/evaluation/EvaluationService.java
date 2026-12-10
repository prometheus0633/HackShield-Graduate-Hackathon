package com.hackshield.vericlaim.evaluation;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.FraudRisk;
import com.hackshield.vericlaim.domain.Route;
import com.hackshield.vericlaim.metrics.MetricsService;
import com.hackshield.vericlaim.metrics.MetricsSnapshot;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import com.hackshield.vericlaim.store.SyntheticCaseRepository;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Runs the four supplied cases and the eight held-out cases, and measures each set against its
 * expected outcomes. The two sets are scored apart: only the held-out score says anything about
 * claims the rules were not developed on.
 *
 * <p>This is the experimental protocol in executable form: one run, every metric
 * RESULTS_EXPECTATIONS.md asks for, and the artefacts written to {@code results/} so the figures in
 * the report can be regenerated rather than transcribed.
 */
@Service
public class EvaluationService {

    private static final Logger log = LoggerFactory.getLogger(EvaluationService.class);

    private final ClaimService claimService;
    private final SyntheticCaseRepository syntheticCases;
    private final MetricsService metrics;
    private final VeriClaimProperties properties;
    private final ObjectMapper objectMapper;
    private final SensitivityAnalysis sensitivity;

    public EvaluationService(ClaimService claimService, SyntheticCaseRepository syntheticCases,
                             MetricsService metrics, VeriClaimProperties properties,
                             ObjectMapper objectMapper, SensitivityAnalysis sensitivity) {
        this.sensitivity = sensitivity;
        this.claimService = claimService;
        this.syntheticCases = syntheticCases;
        this.metrics = metrics;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    /**
     * @param writeArtefacts whether to write results/ to disk; the test suite runs with this off
     *                       except for the one test that regenerates the committed artefacts
     */
    public EvaluationReport run(boolean writeArtefacts) {
        metrics.reset();
        List<ProcessedClaim> processed = claimService.runAllSyntheticCases();
        // The operational figures describe the development run, taken before the held-out run.
        MetricsSnapshot snapshot = metrics.snapshot();
        DatasetScore development = score("development",
                "The four supplied cases. The rules were developed on them, so this is not a "
                        + "generalisation measure.",
                processed, syntheticCases::findExpected);

        List<ProcessedClaim> holdoutProcessed = claimService.runHoldoutCases();
        DatasetScore holdout = score("holdout",
                "Eight cases written from the contract after the rules, expected results committed "
                        + "before the first run. This is the generalisation measure.",
                holdoutProcessed, syntheticCases::findHoldoutExpected);

        Map<String, Long> routeDistribution = new LinkedHashMap<>();
        Map<String, Long> decisionDistribution = new LinkedHashMap<>();
        for (ProcessedClaim claim : processed) {
            routeDistribution.merge(claim.decision().route().value(), 1L, Long::sum);
            decisionDistribution.merge(claim.decision().decision().value(), 1L, Long::sum);
        }

        EvaluationReport report = new EvaluationReport(
                OffsetDateTime.now(),
                describeConfiguration(),
                development.caseCount(),
                development.decisionAccuracy(),
                development.routeAccuracy(),
                development.fraudRiskAccuracy(),
                development.fullyCorrectRate(),
                development.requiredCitationCoverage(),
                snapshot.citationValidityRate(),
                snapshot.decisionsWithoutValidCitation(),
                snapshot.humanReviewRate(),
                snapshot.automaticRate(),
                routeDistribution,
                decisionDistribution,
                development.fraudConfusionMatrix(),
                development.fraudPrecision(),
                development.fraudRecall(),
                development.fraudF1(),
                development.fraudScoreByCase(),
                snapshot.avgLatencyMs(),
                snapshot.p95LatencyMs(),
                snapshot.estimatedCostPerClaimEur(),
                development.cases(),
                development.falsePositives(),
                development.falseNegatives(),
                snapshot,
                holdout,
                sensitivity.run());

        if (writeArtefacts) {
            List<ProcessedClaim> all = new ArrayList<>(processed);
            all.addAll(holdoutProcessed);
            writeArtefacts(report, all);
        }
        log.info("Evaluation complete: development fully correct {}, held-out fully correct {}",
                development.fullyCorrectRate(), holdout.fullyCorrectRate());
        return report;
    }

    /** Scores one dataset against its expected results. */
    DatasetScore score(String dataset, String description, List<ProcessedClaim> processed,
                       Function<String, Optional<SyntheticCaseRepository.ExpectedResult>> expectedFor) {
        List<CaseOutcome> outcomes = new ArrayList<>();
        int decisionScored = 0;
        int decisionMatches = 0;
        int routeScored = 0;
        int routeMatches = 0;
        int riskScored = 0;
        int riskMatches = 0;
        int amountScored = 0;
        int amountMatches = 0;
        int fullyCorrect = 0;
        int requiredCitationsTotal = 0;
        int requiredCitationsFound = 0;
        int citationsChecked = 0;
        int citationsResolved = 0;
        int truePositives = 0;
        int falsePositives = 0;
        int trueNegatives = 0;
        int falseNegatives = 0;
        List<String> falsePositiveCases = new ArrayList<>();
        List<String> falseNegativeCases = new ArrayList<>();
        List<String> misses = new ArrayList<>();
        Map<String, Double> fraudScores = new LinkedHashMap<>();

        for (ProcessedClaim claim : processed) {
            ClaimDecision decision = claim.decision();
            SyntheticCaseRepository.ExpectedResult expected =
                    expectedFor.apply(claim.claimId()).orElse(null);

            String expectedDecision = expected == null ? null : expected.coverageDecision();
            String expectedRoute = expected == null ? null : expected.route();
            String expectedRisk = expected == null ? null : expected.fraudRisk();
            Integer expectedAmount = expected == null ? null : expected.eligibleAmountEur();

            // A null expectation is not scored and counts as a match.
            boolean decisionOk = expectedDecision == null
                    || expectedDecision.equalsIgnoreCase(decision.decision().value());
            boolean routeOk = expectedRoute == null
                    || expectedRoute.equalsIgnoreCase(decision.route().value());
            boolean riskOk = expectedRisk == null
                    || expectedRisk.equalsIgnoreCase(decision.fraudRisk().value());
            boolean amountOk = expectedAmount == null
                    || expectedAmount.equals(decision.eligibleAmountEur());
            if (expectedDecision != null) {
                decisionScored++;
                decisionMatches += decisionOk ? 1 : 0;
            }
            if (expectedRoute != null) {
                routeScored++;
                routeMatches += routeOk ? 1 : 0;
            }
            if (expectedRisk != null) {
                riskScored++;
                riskMatches += riskOk ? 1 : 0;
            }
            if (expectedAmount != null) {
                amountScored++;
                amountMatches += amountOk ? 1 : 0;
            }

            List<String> required = expected == null ? List.of() : expected.requiredCitations();
            List<String> missing = required.stream()
                    .filter(citation -> !decision.citations().contains(citation))
                    .toList();
            requiredCitationsTotal += required.size();
            requiredCitationsFound += required.size() - missing.size();
            citationsChecked += decision.citations().size();
            citationsResolved += decision.citations().size() - claim.citationCheck().unknown().size();

            // Fraud confusion: positive means "should be escalated as a fraud risk".
            boolean expectedPositive = "high".equalsIgnoreCase(String.valueOf(expectedRisk))
                    || "fraud_review".equalsIgnoreCase(String.valueOf(expectedRoute));
            boolean predictedPositive = decision.route() == Route.FRAUD_REVIEW
                    || decision.fraudRisk() == FraudRisk.HIGH;
            if (expectedPositive && predictedPositive) {
                truePositives++;
            } else if (!expectedPositive && predictedPositive) {
                falsePositives++;
                falsePositiveCases.add(claim.claimId());
            } else if (expectedPositive) {
                falseNegatives++;
                falseNegativeCases.add(claim.claimId());
            } else {
                trueNegatives++;
            }
            fraudScores.put(claim.claimId(), decision.fraudScore());

            CaseOutcome outcome = new CaseOutcome(
                    claim.claimId(),
                    expectedDecision,
                    decision.decision().value(),
                    decisionOk,
                    expectedRoute,
                    decision.route().value(),
                    routeOk,
                    expectedRisk,
                    decision.fraudRisk().value(),
                    riskOk,
                    required,
                    decision.citations(),
                    missing,
                    missing.isEmpty(),
                    claim.citationCheck().unknown().isEmpty(),
                    decision.fraudScore(),
                    decision.fraudSignals(),
                    decision.eligibleAmountEur(),
                    expectedAmount,
                    amountOk,
                    decision.confidence(),
                    decision.errorStates(),
                    decision.trace() == null ? 0L : decision.trace().totalDurationMs(),
                    decision.trace() == null ? 0.0 : decision.trace().estimatedCostEur(),
                    claim.evidenceStore().evidences().size(),
                    claim.evidenceStore().consistency().status().value());
            if (outcome.fullyCorrect()) {
                fullyCorrect++;
            } else {
                misses.add(describeMiss(outcome));
            }
            outcomes.add(outcome);
        }

        ConfusionMatrix matrix = new ConfusionMatrix(truePositives, falsePositives,
                trueNegatives, falseNegatives);
        return new DatasetScore(
                dataset,
                description,
                processed.size(),
                rate(decisionMatches, decisionScored),
                rate(routeMatches, routeScored),
                rate(riskMatches, riskScored),
                amountScored == 0 ? 1.0 : rate(amountMatches, amountScored),
                rate(fullyCorrect, processed.size()),
                requiredCitationsTotal == 0 ? 1.0 : rate(requiredCitationsFound, requiredCitationsTotal),
                citationsChecked == 0 ? 1.0 : rate(citationsResolved, citationsChecked),
                matrix,
                matrix.precision(),
                matrix.recall(),
                matrix.f1(),
                fraudScores,
                falsePositiveCases,
                falseNegativeCases,
                misses,
                outcomes);
    }

    private static String describeMiss(CaseOutcome o) {
        List<String> parts = new ArrayList<>();
        if (!o.decisionMatches()) {
            parts.add("decision %s, expected %s".formatted(o.actualDecision(), o.expectedDecision()));
        }
        if (!o.routeMatches()) {
            parts.add("route %s, expected %s".formatted(o.actualRoute(), o.expectedRoute()));
        }
        if (!o.fraudRiskMatches()) {
            parts.add("fraud risk %s, expected %s".formatted(o.actualFraudRisk(), o.expectedFraudRisk()));
        }
        if (!o.citationsSatisfied()) {
            parts.add("missing citations " + o.missingRequiredCitations());
        }
        if (!o.allCitationsResolve()) {
            parts.add("unresolved citations");
        }
        if (!o.eligibleAmountMatches()) {
            parts.add("eligible amount %s, expected %s".formatted(o.eligibleAmountEur(),
                    o.expectedEligibleAmountEur()));
        }
        return o.claimId() + ": " + String.join("; ", parts);
    }

    private String describeConfiguration() {
        return ("fraud.base-rate=%s, fraud.medium=%s, fraud.high=%s, amount-tolerance=%s, "
                + "min-automatic-confidence=%s, damage-analyzer=%s, llm=%s, weights=%s")
                .formatted(
                        properties.getFraud().getBaseRate(),
                        properties.getFraud().getMediumThreshold(),
                        properties.getFraud().getHighThreshold(),
                        properties.getFraud().getAmountMismatchTolerance(),
                        properties.getDecision().getMinAutomaticConfidence(),
                        !properties.getAi().getVisionServiceUrl().isBlank()
                                ? "ai-service " + properties.getAi().getVisionServiceUrl()
                                        + " (falls back to svg-geometry)"
                                : properties.getAi().getDamageAnalyzerUrl().isBlank()
                                        ? "svg-geometry (local)" : properties.getAi().getDamageAnalyzerUrl(),
                        properties.getAi().getLlmUrl().isBlank() ? "disabled" : "enabled",
                        properties.getFraud().getWeights());
    }

    /** Writes the artefacts RESULTS_EXPECTATIONS.md asks each team to publish. */
    private void writeArtefacts(EvaluationReport report, List<ProcessedClaim> processed) {
        try {
            Path root = Path.of(properties.getData().getResultsDir()).toAbsolutePath();
            Path decisions = root.resolve("decisions");
            Path stores = root.resolve("evidence-stores");
            Path letters = root.resolve("letters");
            Files.createDirectories(decisions);
            Files.createDirectories(stores);
            Files.createDirectories(letters);

            objectMapper.writerWithDefaultPrettyPrinter()
                    .writeValue(root.resolve("evaluation-report.json").toFile(), report);

            for (ProcessedClaim claim : processed) {
                objectMapper.writerWithDefaultPrettyPrinter()
                        .writeValue(decisions.resolve(claim.claimId() + ".json").toFile(),
                                claim.decision());
                objectMapper.writerWithDefaultPrettyPrinter()
                        .writeValue(stores.resolve(claim.claimId() + ".json").toFile(),
                                claim.evidenceStore());
                if (claim.decision().letterDraft() != null) {
                    Files.writeString(letters.resolve(claim.claimId() + ".txt"),
                            claim.decision().letterDraft());
                }
            }

            // results/example-decision.json is the file the evaluators look for by name.
            processed.stream()
                    .filter(claim -> "CLM-SYN-001".equals(claim.claimId()))
                    .findFirst()
                    .or(() -> processed.stream().findFirst())
                    .ifPresent(claim -> {
                        try {
                            objectMapper.writerWithDefaultPrettyPrinter()
                                    .writeValue(root.resolve("example-decision.json").toFile(),
                                            claim.decision());
                        } catch (Exception e) {
                            log.error("Could not write example-decision.json: {}", e.toString());
                        }
                    });

            log.info("Evaluation artefacts written to {}", root);
        } catch (Exception e) {
            log.error("Could not write the evaluation artefacts: {}", e.toString());
        }
    }

    private static double rate(int numerator, int denominator) {
        return denominator == 0 ? 0.0 : Math.round((double) numerator / denominator * 1000.0) / 1000.0;
    }
}
