from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=128)
class LoginIn(BaseModel):
    email: str
    password: str
class ForgotIn(BaseModel):
    email: str
class ResetIn(BaseModel):
    token: str
    password: str = Field(min_length=8, max_length=128)
class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
class OrgIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
class MemberIn(BaseModel):
    email: str
    role: str = "member"
class CaseIn(BaseModel):
    organization_id: str
    title: str = Field(min_length=1, max_length=300)
    case_number: str = ""
    case_type: str = "civil"
    jurisdiction: str = ""
    court: str = ""
    description: str = ""
    meta: dict = {}
class CasePatch(BaseModel):
    title: str | None = None
    case_number: str | None = None
    case_type: str | None = None
    status: str | None = None
    jurisdiction: str | None = None
    court: str | None = None
    description: str | None = None
    meta: dict | None = None
class PartyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    party_type: str = "petitioner"
    contact: str = ""
    notes: str = ""
class PartyPatch(BaseModel):
    name: str | None = None
    party_type: str | None = None
    contact: str | None = None
    notes: str | None = None
class PermissionIn(BaseModel):
    email: str
    level: str = "view"
