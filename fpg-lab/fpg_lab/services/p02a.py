from sqlalchemy import select

from fpg_lab.core.exceptions import NotFoundError
from fpg_lab.database.models import P02Attempt, P02Candidate, P02Run
from fpg_lab.services.common import SystemConfigurationService


class P02AService:
    def __init__(self, session, codec=None):
        self.session = session
        self.codec = codec

    def create_experiment(self, payload):
        config, validated = SystemConfigurationService(self.session, self.codec).for_flow(
            payload.system_configuration_id, "p02a"
        )
        settings = payload.model_dump(
            mode="json", exclude={"floor_plan_request", "system_configuration_id"}
        )
        run = P02Run(
            status="queued",
            request=payload.floor_plan_request.model_dump(mode="json"),
            settings=settings,
            system_configuration_id=config.id,
            system_configuration_snapshot=validated.payload,
            system_configuration_hash=config.config_hash,
            fpg_core_version=validated.fpg_core_version,
        )
        self.session.add(run)
        self.session.commit()
        return run

    def get_experiment(self, run_id):
        run = self.session.get(P02Run, run_id)
        if run is None:
            raise NotFoundError("p02a_experiment_not_found", f"P02A run {run_id} was not found.")
        return run

    def request_termination(self, run_id):
        run = self.get_experiment(run_id)
        if run.status in ("queued", "running"):
            run.status = "termination_requested"
            self.session.commit()
        return run

    def observations(self, run_id):
        candidates = list(
            self.session.scalars(
                select(P02Candidate)
                .where(P02Candidate.run_id == run_id)
                .order_by(P02Candidate.number)
            )
        )
        ids = [item.id for item in candidates]
        attempts = list(
            self.session.scalars(
                select(P02Attempt).where(P02Attempt.candidate_id.in_(ids)).order_by(P02Attempt.id)
            )
        )
        return candidates, attempts
