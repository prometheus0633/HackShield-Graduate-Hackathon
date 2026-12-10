package com.hackshield.vericlaim.agents;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class UnwitnessedMarkerTest {

    private static final List<String> MARKERS = List.of("nuit", "overnight", "sans temoin");

    @Test
    @DisplayName("Markers match whole words and phrases only, never inside a longer word")
    void matchesWholeWordsOnly() {
        assertThat(FormAgent.markersIn("vehicule raye pendant la nuit.", MARKERS)).containsExactly("nuit");
        assertThat(FormAgent.markersIn("an overnight incident", MARKERS)).containsExactly("overnight");
        assertThat(FormAgent.markersIn("choc constate, sans temoin", MARKERS)).containsExactly("sans temoin");
        assertThat(FormAgent.markersIn("retour a minuit, accrochage", MARKERS)).isEmpty();
        assertThat(FormAgent.markersIn("nuitamment", MARKERS)).isEmpty();
    }
}
