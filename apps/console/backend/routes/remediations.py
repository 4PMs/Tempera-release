import secrets
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from console.contracts.models import RemediationCreate, RetestCreate
from ..runs.verification import verify


def create_router(store, directory, run_bundle, finding_ids=None):
    router = APIRouter()

    def _remediation_or_404(remediation_id):
        record = store.get_remediation(remediation_id)
        if record is None:
            raise HTTPException(404, "remediation not found")
        return record

    def _validate_finding(run_id, finding_id):
        if finding_id and finding_ids is not None and finding_id not in finding_ids(run_id):
            raise HTTPException(422, "finding id does not belong to the selected Run")

    def _verdict(remediation: dict, retest_run_id: str | None = None) -> dict:
        retests = store.list_retests(remediation["remediation_id"])
        if retest_run_id is not None and retest_run_id not in {item["retest_run_id"] for item in retests}:
            raise HTTPException(404, "retest Run is not linked to this remediation")
        selected = next((item for item in retests if item["retest_run_id"] == retest_run_id), None) if retest_run_id else (retests[0] if retests else None)
        chosen = selected["retest_run_id"] if selected else None
        return {**verify(remediation, run_bundle(remediation["baseline_run_id"]), run_bundle(chosen) if chosen else None),
                "original_finding_id": remediation.get("original_finding_id"),
                "retest_finding_id": selected.get("retest_finding_id") if selected else None}




    @router.post("/api/remediations", status_code=201)
    def create_remediation(body: RemediationCreate):
        directory(body.baseline_run_id)
        _validate_finding(body.baseline_run_id, body.original_finding_id)
        return store.create_remediation(
            f"rem-{secrets.token_hex(6)}",
            body.baseline_run_id,
            body.original_finding_id,
            body.kind,
            body.scope,
            body.title,
            body.description,
            list(dict.fromkeys(body.techniques)),
            body.applied_at,
        )


    @router.get("/api/remediations")
    def list_remediations(baseline_run_id: str | None = Query(None)):
        return [
            {
                **item,
                "retest_run_ids": [
                    retest["retest_run_id"]
                    for retest in store.list_retests(item["remediation_id"])
                ],
                "retests": store.list_retests(item["remediation_id"]),
            }
            for item in store.list_remediations(baseline_run_id)
        ]


    @router.post("/api/remediations/{remediation_id}/apply")
    def apply_remediation(remediation_id: str):
        _remediation_or_404(remediation_id)
        return store.mark_remediation_applied(remediation_id)


    @router.post("/api/remediations/{remediation_id}/retests", status_code=201)
    def add_retest(remediation_id: str, body: RetestCreate):
        remediation = _remediation_or_404(remediation_id)
        if remediation["kind"] != "applied":
            raise HTTPException(409, "mark the remediation as applied before linking a retest Run")
        if body.retest_run_id == remediation["baseline_run_id"]:
            raise HTTPException(400, "the retest Run must differ from the baseline Run")
        directory(body.retest_run_id)
        _validate_finding(body.retest_run_id, body.retest_finding_id)
        return store.add_retest(
            f"rt-{secrets.token_hex(6)}", remediation_id, body.retest_run_id, body.retest_finding_id
        )


    @router.get("/api/remediations/{remediation_id}/verification")
    def remediation_verification(
        remediation_id: str,
        retest_run_id: str | None = Query(None),
        download: bool = Query(False),
    ):
        """The verdict for one remediation: against the given retest Run, else the newest linked one, else pending/predicted."""
        remediation = _remediation_or_404(remediation_id)
        headers = (
            {"Content-Disposition": f'attachment; filename="{remediation_id}-verification.json"'}
            if download
            else None
        )
        return JSONResponse(_verdict(remediation, retest_run_id), headers=headers)


    @router.get("/api/runs/{run_id}/verifications")
    def run_verifications(run_id: str):
        """Every remediation registered against this baseline Run, each with its current verdict."""
        directory(run_id)
        return [_verdict(item) for item in store.list_remediations(run_id)]

    return router
