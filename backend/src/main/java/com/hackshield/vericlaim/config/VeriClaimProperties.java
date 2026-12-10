package com.hackshield.vericlaim.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Every tunable of the pipeline, in one place, so the report can state the exact configuration a
 * measurement was taken under.
 */
@ConfigurationProperties(prefix = "vericlaim")
public class VeriClaimProperties {

    private final Data data = new Data();
    private final Fraud fraud = new Fraud();
    private final Ai ai = new Ai();
    private final Cost cost = new Cost();
    private final Decision decision = new Decision();
    private final Store store = new Store();
    private final Security security = new Security();

    public Store getStore() {
        return store;
    }

    public Security getSecurity() {
        return security;
    }

    public static class Store {
        /** Where claims and reviews are journaled; "none" or blank keeps them in memory only. */
        private String dir = "var";

        public String getDir() {
            return dir;
        }

        public void setDir(String dir) {
            this.dir = dir;
        }
    }

    public static class Security {
        /**
         * Token a reviewer must present to record verdicts, reset counters or write artefacts.
         * Blank: a random token is generated at startup and printed in the log.
         */
        private String reviewerToken = "";

        public String getReviewerToken() {
            return reviewerToken;
        }

        public void setReviewerToken(String reviewerToken) {
            this.reviewerToken = reviewerToken;
        }
    }

    public Data getData() {
        return data;
    }

    public Fraud getFraud() {
        return fraud;
    }

    public Ai getAi() {
        return ai;
    }

    public Cost getCost() {
        return cost;
    }

    public Decision getDecision() {
        return decision;
    }

    public static class Data {
        /** Root of the starter kit data directory. */
        private String root = "../data";
        /** Root of the starter kit contracts directory (JSON schemas). */
        private String contracts = "../contracts";
        /** Where evaluation artefacts are written. */
        private String resultsDir = "../results";

        public String getRoot() {
            return root;
        }

        public void setRoot(String root) {
            this.root = root;
        }

        public String getContracts() {
            return contracts;
        }

        public void setContracts(String contracts) {
            this.contracts = contracts;
        }

        public String getResultsDir() {
            return resultsDir;
        }

        public void setResultsDir(String resultsDir) {
            this.resultsDir = resultsDir;
        }
    }

    public static class Fraud {
        /**
         * Portfolio base rate. A file with no firing signal still carries the prior probability of
         * the book, never a score of exactly zero: no fraud verdict is presented as a certainty.
         */
        private double baseRate = 0.12;
        /** Score at or above which the file is treated as medium risk. */
        private double mediumThreshold = 0.35;
        /** Score at or above which the file is routed to fraud review. */
        private double highThreshold = 0.65;
        /** Relative gap between declared amount and documented estimate that counts as a mismatch. */
        private double amountMismatchTolerance = 0.20;
        /** A policy younger than this many days at the incident date is a soft signal. */
        private int recentPolicyDays = 60;
        /**
         * Weight of each fraud rule, by rule id. A rule absent from the map keeps the default set in
         * {@code FraudRules}. The weights are expert-set, not learned: there are no labelled
         * claims to learn from, which is why the evaluation reports their sensitivity.
         */
        private java.util.Map<String, Double> weights = new java.util.LinkedHashMap<>();
        /** Words (matched as whole words) that mark an incident nobody witnessed. */
        private java.util.List<String> unwitnessedMarkers = new java.util.ArrayList<>(java.util.List.of(
                "alleged", "allegedly", "overnight", "pretendu", "presume", "nuit", "sans temoin",
                "no witness", "unwitnessed", "aurait"));
        /** Highest amount a minor visible damage explains, in EUR. */
        private int minorCeilingEur = 1500;
        /** Highest amount a moderate visible damage explains, in EUR. */
        private int moderateCeilingEur = 4000;

        public double weight(String ruleId, double defaultWeight) {
            Double configured = weights.get(ruleId);
            return configured == null ? defaultWeight : configured;
        }

        public java.util.Map<String, Double> getWeights() {
            return weights;
        }

        public void setWeights(java.util.Map<String, Double> weights) {
            this.weights = weights == null ? new java.util.LinkedHashMap<>() : new java.util.LinkedHashMap<>(weights);
        }

        public java.util.List<String> getUnwitnessedMarkers() {
            return unwitnessedMarkers;
        }

        public void setUnwitnessedMarkers(java.util.List<String> unwitnessedMarkers) {
            this.unwitnessedMarkers = unwitnessedMarkers == null ? new java.util.ArrayList<>()
                    : new java.util.ArrayList<>(unwitnessedMarkers);
        }

        public int getMinorCeilingEur() {
            return minorCeilingEur;
        }

        public void setMinorCeilingEur(int minorCeilingEur) {
            this.minorCeilingEur = minorCeilingEur;
        }

        public int getModerateCeilingEur() {
            return moderateCeilingEur;
        }

        public void setModerateCeilingEur(int moderateCeilingEur) {
            this.moderateCeilingEur = moderateCeilingEur;
        }

        public double getBaseRate() {
            return baseRate;
        }

        public void setBaseRate(double baseRate) {
            this.baseRate = baseRate;
        }

        public double getMediumThreshold() {
            return mediumThreshold;
        }

        public void setMediumThreshold(double mediumThreshold) {
            this.mediumThreshold = mediumThreshold;
        }

        public double getHighThreshold() {
            return highThreshold;
        }

        public void setHighThreshold(double highThreshold) {
            this.highThreshold = highThreshold;
        }

        public double getAmountMismatchTolerance() {
            return amountMismatchTolerance;
        }

        public void setAmountMismatchTolerance(double amountMismatchTolerance) {
            this.amountMismatchTolerance = amountMismatchTolerance;
        }

        public int getRecentPolicyDays() {
            return recentPolicyDays;
        }

        public void setRecentPolicyDays(int recentPolicyDays) {
            this.recentPolicyDays = recentPolicyDays;
        }
    }

    public static class Ai {
        /**
         * Optional HTTP endpoint of the vision service (the VehiDE damage model). When blank, the
         * built-in deterministic SVG geometry analyzer is used and the pipeline stays fully offline.
         */
        private String damageAnalyzerUrl = "";
        private int damageAnalyzerTimeoutMs = 4000;
        /**
         * Base URL of the team's Python AI service (ai-service/), e.g. http://localhost:8000. When
         * set, images go to its /extract/image endpoint first, and every claim also gets its second
         * opinion from /extract/form, /extract/document and /analyze/contract. Blank: not used.
         */
        private String visionServiceUrl = "";
        /**
         * A CPU-run vision model can take minutes per image. The service's guidance for its local CPU
         * profile (300 s provider timeout, no retries) is a read timeout of at least 330 s.
         */
        private int visionServiceTimeoutMs = 330_000;

        public String getVisionServiceUrl() {
            return visionServiceUrl;
        }

        public void setVisionServiceUrl(String visionServiceUrl) {
            this.visionServiceUrl = visionServiceUrl;
        }

        public int getVisionServiceTimeoutMs() {
            return visionServiceTimeoutMs;
        }

        public void setVisionServiceTimeoutMs(int visionServiceTimeoutMs) {
            this.visionServiceTimeoutMs = visionServiceTimeoutMs;
        }
        /** Optional LLM endpoint used only to polish the outbound letter. Never to decide. */
        private String llmUrl = "";
        private String llmModel = "";

        public String getDamageAnalyzerUrl() {
            return damageAnalyzerUrl;
        }

        public void setDamageAnalyzerUrl(String damageAnalyzerUrl) {
            this.damageAnalyzerUrl = damageAnalyzerUrl;
        }

        public int getDamageAnalyzerTimeoutMs() {
            return damageAnalyzerTimeoutMs;
        }

        public void setDamageAnalyzerTimeoutMs(int damageAnalyzerTimeoutMs) {
            this.damageAnalyzerTimeoutMs = damageAnalyzerTimeoutMs;
        }

        public String getLlmUrl() {
            return llmUrl;
        }

        public void setLlmUrl(String llmUrl) {
            this.llmUrl = llmUrl;
        }

        public String getLlmModel() {
            return llmModel;
        }

        public void setLlmModel(String llmModel) {
            this.llmModel = llmModel;
        }
    }

    public static class Cost {
        /** Estimated compute cost of one fully local run, in EUR. */
        private double localRunEur = 0.0004;
        /** Estimated cost of one remote vision call, in EUR. */
        private double visionCallEur = 0.0021;
        /** Estimated cost of one letter-polishing LLM call, in EUR. */
        private double llmCallEur = 0.0038;

        public double getLocalRunEur() {
            return localRunEur;
        }

        public void setLocalRunEur(double localRunEur) {
            this.localRunEur = localRunEur;
        }

        public double getVisionCallEur() {
            return visionCallEur;
        }

        public void setVisionCallEur(double visionCallEur) {
            this.visionCallEur = visionCallEur;
        }

        public double getLlmCallEur() {
            return llmCallEur;
        }

        public void setLlmCallEur(double llmCallEur) {
            this.llmCallEur = llmCallEur;
        }
    }

    public static class Decision {
        /** Below this confidence the file goes to a human even when the rules produced a verdict. */
        private double minAutomaticConfidence = 0.70;
        /** Retries granted to a failing specialist agent before it is marked degraded. */
        private int agentRetries = 1;
        /** Attempts allowed to produce a schema-valid, fully cited decision. */
        private int maxRegenerations = 1;

        public double getMinAutomaticConfidence() {
            return minAutomaticConfidence;
        }

        public void setMinAutomaticConfidence(double minAutomaticConfidence) {
            this.minAutomaticConfidence = minAutomaticConfidence;
        }

        public int getAgentRetries() {
            return agentRetries;
        }

        public void setAgentRetries(int agentRetries) {
            this.agentRetries = agentRetries;
        }

        public int getMaxRegenerations() {
            return maxRegenerations;
        }

        public void setMaxRegenerations(int maxRegenerations) {
            this.maxRegenerations = maxRegenerations;
        }
    }
}
