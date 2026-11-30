from pydantic import BaseModel, ConfigDict, Field, model_validator


class ReplayInput(BaseModel):
    """UTF-8 contents of the three files consumed by the offline Agent."""

    model_config = ConfigDict(extra="forbid")
    rule: str = Field(max_length=65536)
    target_logs: str = Field(max_length=1048576)
    control_logs: str = Field(max_length=1048576)

    @model_validator(mode="after")
    def check_sizes(self):
        if len(self.rule.encode()) > 65536:
            raise ValueError("rule exceeds 64 KiB")
        if len(self.target_logs.encode()) + len(self.control_logs.encode()) > 1048576:
            raise ValueError("combined logs exceed 1 MiB")
        return self
