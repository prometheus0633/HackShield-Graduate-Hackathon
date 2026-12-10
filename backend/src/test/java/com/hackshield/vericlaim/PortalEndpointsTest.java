package com.hackshield.vericlaim;

import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.hasSize;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

/** Endpoints added for the review portal: reference data and attachment display. */
@SpringBootTest
@AutoConfigureMockMvc
class PortalEndpointsTest {

    @Autowired
    private MockMvc mockMvc;

    @Test
    @DisplayName("The catalog lists the seven policies (four supplied, three held-out), the four cases and the demo files")
    void catalogExposesReferenceData() throws Exception {
        mockMvc.perform(get("/api/catalog/policies"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(7)))
                .andExpect(jsonPath("$[*].policy_id", hasItem("POL-SYN-AUTO-003")))
                .andExpect(jsonPath("$[*].policy_id", hasItem("POL-HOLD-001")));

        mockMvc.perform(get("/api/catalog/cases"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(4)))
                .andExpect(jsonPath("$[0].claim.claim_id").value("CLM-SYN-001"))
                .andExpect(jsonPath("$[0].expected.coverage_decision").value("covered"));

        mockMvc.perform(get("/api/catalog/attachments"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].path", hasItem("../sample-claim/damage-left-side.svg")))
                .andExpect(jsonPath("$[*].path", hasItem("../sample-claim/repair-estimate.txt")))
                .andExpect(jsonPath("$[*].file_name", org.hamcrest.Matchers.not(hasItem("claim.json"))));
    }

    @Test
    @DisplayName("A claim's own attachment is served inert, with no active content allowed")
    void servesADeclaredAttachment() throws Exception {
        mockMvc.perform(post("/api/claims/synthetic/CLM-SYN-001/run")).andExpect(status().isOk());

        mockMvc.perform(get("/api/claims/CLM-SYN-001/attachments/0"))
                .andExpect(status().isOk())
                .andExpect(content().contentType("image/svg+xml"))
                .andExpect(header().string("X-Content-Type-Options", "nosniff"))
                .andExpect(header().string("Content-Security-Policy", containsString("sandbox")))
                .andExpect(content().string(containsString("<svg")));

        mockMvc.perform(get("/api/claims/CLM-SYN-001/attachments/1"))
                .andExpect(status().isOk())
                .andExpect(content().string(containsString("1850")));
    }

    @Test
    @DisplayName("Attachments cannot be used to read files outside what the claim declared")
    void refusesAnythingTheClaimDidNotDeclare() throws Exception {
        mockMvc.perform(post("/api/claims/synthetic/CLM-SYN-001/run")).andExpect(status().isOk());
        mockMvc.perform(get("/api/claims/CLM-SYN-001/attachments/7")).andExpect(status().isNotFound());
        mockMvc.perform(get("/api/claims/CLM-SYN-001/attachments/-1")).andExpect(status().isNotFound());
        mockMvc.perform(get("/api/claims/NO-SUCH-CLAIM/attachments/0")).andExpect(status().isNotFound());

        String escaping = """
                {"claim_id": "CLM-ESCAPE", "policy_id": "POL-SYN-AUTO-001",
                 "incident": {"date": "2026-11-17", "type": "collision", "description": "x"},
                 "estimated_amount_eur": 100,
                 "attachments": ["../../../../../../etc/passwd.txt"]}""";
        mockMvc.perform(post("/api/claims").contentType(MediaType.APPLICATION_JSON).content(escaping))
                .andExpect(status().isOk());
        mockMvc.perform(get("/api/claims/CLM-ESCAPE/attachments/0")).andExpect(status().isNotFound());
    }
}
