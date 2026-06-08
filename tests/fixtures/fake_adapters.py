from iseval.models import PipelineFlag


class CleanAdapter:
    product = "x"

    def flags_for_sentence(self, text: str) -> list[PipelineFlag]:
        return []


class DirtyAdapter:
    product = "x"

    def flags_for_sentence(self, text: str) -> list[PipelineFlag]:
        return [PipelineFlag(category="X", start=0, end=0, message="x", layer="test")]
