package com.hackshield.vericlaim;

import static org.assertj.core.api.Assertions.assertThat;

import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.TraceStep;
import com.hackshield.vericlaim.orchestration.ClaimService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/** The AI service configured but down: every claim is decided as before and the trace says why. */
@SpringBootTest(properties = "vericlaim.ai.vision-service-url=http://127.0.0.1:1")
class AiServiceUnreachableTest {

    @Autowired
    private ClaimService claimService;

    @Test
    void decisionsAreUnchangedAndTheOutageIsTraced() {
        ClaimDecision decision = claimService.runSyntheticCase("CLM-SYN-001").decision();
        assertThat(decision.decision().value()).isEqualTo("covered");
        assertThat(decision.eligibleAmountEur()).isEqualTo(1550);

        TraceStep step = decision.trace().steps().stream()
                .filter(s -> s.step().equals("ai-service-crosscheck")).findFirst().orElseThrow();
        assertThat(step.status()).isEqualTo(TraceStep.DEGRADED);
        assertThat(step.detail()).contains("Indisponible", "injoignable");
    }
}
