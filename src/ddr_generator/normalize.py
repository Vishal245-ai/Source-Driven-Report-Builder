from __future__ import annotations

from collections import defaultdict

from .models import Conflict, EvidenceBundle, Observation, SourceRef
from .utils import normalize_space, slugify


class EvidenceNormalizer:
    def normalize(self, bundle: EvidenceBundle) -> EvidenceBundle:
        grouped: dict[tuple[str, str], list[Observation]] = defaultdict(list)
        for observation in bundle.inspection_observations + bundle.thermal_observations:
            key = (slugify(observation.area), slugify(observation.issue_type))
            grouped[key].append(observation)

        merged_observations: list[Observation] = []
        conflicts: list[Conflict] = list(bundle.conflicts)

        for (_, _), items in grouped.items():
            if len(items) == 1:
                merged_observations.append(items[0])
                continue
            primary = items[0].model_copy(deep=True)
            descriptions = []
            image_ids: list[str] = []
            refs: list[SourceRef] = []
            confidences = []
            pages: set[int] = set()
            causes: set[str] = set()
            areas: set[str] = set()

            for item in items:
                descriptions.append(item.description)
                image_ids.extend(item.evidence_image_ids)
                refs.extend(item.supporting_refs)
                confidences.append(item.confidence)
                pages.update(item.source_pages)
                if item.probable_cause_hint:
                    causes.add(item.probable_cause_hint)
                areas.add(item.area)

            primary.description = normalize_space(" ".join(dict.fromkeys(descriptions)))
            primary.evidence_image_ids = list(dict.fromkeys(image_ids))
            primary.supporting_refs = refs
            primary.source_pages = sorted(pages)
            primary.confidence = round(sum(confidences) / len(confidences), 2)
            primary.probable_cause_hint = "; ".join(sorted(causes)) if causes else "Not Available"
            if len(areas) > 1:
                conflicts.append(
                    Conflict(
                        topic=f"Area merge ambiguity for {primary.issue_type}",
                        values=sorted(areas),
                        source_refs=refs[:4],
                    )
                )
            merged_observations.append(primary)

        bundle.inspection_observations = [obs for obs in merged_observations if obs.side != "thermal"]
        bundle.thermal_observations = [obs for obs in merged_observations if obs.side == "thermal"]
        bundle.conflicts = conflicts
        self._link_images(bundle)
        return bundle

    def _link_images(self, bundle: EvidenceBundle) -> None:
        observations = {obs.id: obs for obs in bundle.inspection_observations + bundle.thermal_observations}
        for image in bundle.images:
            linked: list[str] = []
            for obs in observations.values():
                if image.id in obs.evidence_image_ids:
                    linked.append(obs.id)
            image.linked_observation_ids = linked

