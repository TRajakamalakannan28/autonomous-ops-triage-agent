from pydantic import BaseModel, Field

class RemediationPlan(BaseModel):
    region: str = Field(description="Affected geographic region, e.g., South, North")
    failed_gateway: str = Field(description="Payment gateway experiencing failures")
    backup_gateway: str = Field(description="Healthy alternative payment gateway from the database to reroute traffic to")
    error_code: str = Field(description="Exact error code causing the failure")
    reasoning: str = Field(description="Brief explanation of why this backup gateway was chosen")