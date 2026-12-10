"""Conservative checks for explicit contradictions, not general semantic verification.

Only whole, global statements are matched. A statement about an obscured part must
not invalidate an observation of damage on another visible part.
"""

import re

from app.schemas.errors import ServiceError
from app.utils.normalization import fold

NO_VISIBLE_DAMAGE = re.compile(
    r"(?:the damage is not visible(?: in (?:the|this) image)?|"
    r"no (?:visible )?damage (?:is visible|is detected|can be seen)(?: in (?:the|this) image)?|"
    r"aucun dommage (?:n'est visible|visible)(?: sur (?:l'image|cette image))?)"
)
UNASSESSABLE = re.compile(
    r"(?:(?:i )?(?:cannot|can't|unable to) determine (?:whether|if) "
    r"(?:there is |any )?(?:visible )?damage(?: is present)?|"
    r"(?:the )?(?:image|image quality) (?:is )?(?:too poor|insufficient) to assess damage)"
)


def validate_observation(observation):
    if observation.damage_detected is None:
        return
    for limitation in observation.uncertainties:
        # Full sentences only: never match "damage is not visible on the rear".
        for sentence in re.split(r"[.;!\n]", fold(limitation)):
            sentence = sentence.strip()
            if UNASSESSABLE.fullmatch(sentence) or (
                observation.damage_detected and NO_VISIBLE_DAMAGE.fullmatch(sentence)
            ):
                raise ServiceError(
                    "needs_human_review",
                    "Model damage observation conflicts with its stated limitations.",
                )
