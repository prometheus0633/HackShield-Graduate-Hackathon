package com.hackshield.vericlaim.evaluation;

import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.fraud.FraudRule;
import com.hackshield.vericlaim.metrics.MetricsService;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.store.SyntheticCaseRepository;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.stereotype.Component;

/**
 * Measures how much the outcome depends on the hand-set fraud weights and thresholds.
 *
 * <p>The weights are expert-set, not learned. The honest question is then whether the decisions
 * hinge on their exact values. Each weight, and each threshold, is moved in turn while the others
 * stay put, every case of both datasets is re-run, and every case whose decision, route or risk
 * band changes is listed. Nothing is stored and nothing counts in the live metrics.
 */
@Component
public class SensitivityAnalysis {

    /** One perturbation and the cases it changed. */
    public record Perturbation(String parameter, double baseline, double tested, List<String> changedCases) {
    }

    /** How far a case's fraud score sits from the nearest risk threshold. */
    public record Margin(String claimId, double fraudScore, double nearestThreshold, double margin) {
    }

    /**
     * The whole sweep. {@code margins} is sorted closest first: a case a few hundredths from a
     * threshold is the one a different weighting would flip, whatever the sweep found.
     */
    public record Result(String method, int casesPerRun, int runs, int perturbationsWithChanges,
                         List<Perturbation> perturbations, List<Margin> margins) {
    }

    private static final double[] WEIGHT_FACTORS = {0.75, 1.25};
    private static final double[] THRESHOLD_SHIFTS = {-0.05, 0.05};

    private final ClaimService claimService;
    private final SyntheticCaseRepository cases;
    private final List<FraudRule> rules;
    private final VeriClaimProperties properties;
    private final MetricsService metrics;

    public SensitivityAnalysis(ClaimService claimService, SyntheticCaseRepository cases,
                               List<FraudRule> rules, VeriClaimProperties properties,
                               MetricsService metrics) {
        this.claimService = claimService;
        this.cases = cases;
        this.rules = rules;
        this.properties = properties;
        this.metrics = metrics;
    }

    /**
     * Synchronized and restoring in a finally block: the sweep changes the shared configuration for
     * the duration of each re-run, so two sweeps must never overlap.
     */
    public synchronized Result run() {
        return metrics.withoutRecording(() -> {
            Map<String, String> baseline = outcomes();
            List<Margin> margins = margins();
            List<Perturbation> perturbations = new ArrayList<>();
            VeriClaimProperties.Fraud fraud = properties.getFraud();

            for (FraudRule rule : rules) {
                double original = rule.weight();
                Double configured = fraud.getWeights().get(rule.id());
                for (double factor : WEIGHT_FACTORS) {
                    double tested = Math.min(0.95, round(original * factor));
                    fraud.getWeights().put(rule.id(), tested);
                    try {
                        perturbations.add(new Perturbation("weight " + rule.id(), original, tested,
                                changed(baseline, outcomes())));
                    } finally {
                        if (configured == null) {
                            fraud.getWeights().remove(rule.id());
                        } else {
                            fraud.getWeights().put(rule.id(), configured);
                        }
                    }
                }
            }

            double medium = fraud.getMediumThreshold();
            double high = fraud.getHighThreshold();
            for (double shift : THRESHOLD_SHIFTS) {
                fraud.setMediumThreshold(round(medium + shift));
                try {
                    perturbations.add(new Perturbation("threshold medium", medium, round(medium + shift),
                            changed(baseline, outcomes())));
                } finally {
                    fraud.setMediumThreshold(medium);
                }
                fraud.setHighThreshold(round(high + shift));
                try {
                    perturbations.add(new Perturbation("threshold high", high, round(high + shift),
                            changed(baseline, outcomes())));
                } finally {
                    fraud.setHighThreshold(high);
                }
            }

            int caseCount = cases.claims().size() + cases.holdoutClaims().size();
            int withChanges = (int) perturbations.stream().filter(p -> !p.changedCases().isEmpty()).count();
            return new Result(
                    "Each fraud weight x0.75 and x1.25, each risk threshold -0.05 and +0.05, one at a "
                            + "time; a case counts as changed when its decision, route or risk band moves.",
                    caseCount, perturbations.size(), withChanges, perturbations, margins);
        });
    }

    private List<Margin> margins() {
        double medium = properties.getFraud().getMediumThreshold();
        double high = properties.getFraud().getHighThreshold();
        List<Margin> margins = new ArrayList<>();
        for (boolean holdout : new boolean[] {false, true}) {
            List<ClaimSubmission> submissions = holdout ? cases.holdoutClaims() : cases.claims();
            Path root = holdout ? cases.holdoutDir() : cases.syntheticDir();
            for (ClaimSubmission submission : submissions) {
                double score = claimService.dryRun(submission, root).decision().fraudScore();
                double nearest = Math.abs(score - medium) <= Math.abs(score - high) ? medium : high;
                margins.add(new Margin(submission.claimId(), score, nearest, round(Math.abs(score - nearest))));
            }
        }
        margins.sort(java.util.Comparator.comparingDouble(Margin::margin));
        return margins;
    }

    private Map<String, String> outcomes() {
        Map<String, String> result = new LinkedHashMap<>();
        run(cases.claims(), cases.syntheticDir(), result);
        run(cases.holdoutClaims(), cases.holdoutDir(), result);
        return result;
    }

    private void run(List<ClaimSubmission> submissions, Path root, Map<String, String> into) {
        for (ClaimSubmission submission : submissions) {
            ClaimDecision decision = claimService.dryRun(submission, root).decision();
            into.put(submission.claimId(), decision.decision().value() + "/" + decision.route().value()
                    + "/" + decision.fraudRisk().value());
        }
    }

    private static List<String> changed(Map<String, String> baseline, Map<String, String> now) {
        List<String> changed = new ArrayList<>();
        baseline.forEach((claimId, outcome) -> {
            String after = now.get(claimId);
            if (!outcome.equals(after)) {
                changed.add(claimId + ": " + outcome + " -> " + after);
            }
        });
        return changed;
    }

    private static double round(double value) {
        return Math.round(value * 1000.0) / 1000.0;
    }
}
