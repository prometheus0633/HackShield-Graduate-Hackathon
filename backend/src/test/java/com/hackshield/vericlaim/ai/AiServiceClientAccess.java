package com.hackshield.vericlaim.ai;

import com.fasterxml.jackson.databind.JsonNode;

/** Test-only access to package-private helpers of {@link AiServiceClient}. */
public final class AiServiceClientAccess {
    private AiServiceClientAccess() {
    }

    public static boolean cacheable(JsonNode answer) {
        return AiServiceClient.cacheable(answer);
    }
}
