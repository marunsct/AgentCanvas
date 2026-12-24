"""Project variables (DEV-2): plain settings that differ between environments, such as a CRM's address or an
account id. Blocks refer to one as {"$var": "CRM_URL"}; a run reads the value of its environment (a deployment's,
or the one a builder ran the draft as), else the value for every environment. Unlike secrets, values are shown and
are not masked: keys and passwords belong in secrets, so a name that says it holds one is refused."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from agentcanvas.db.models import Variable
from agentcanvas.errors import InvalidInput, NotFound
from agentcanvas.ids import new_id
from agentcanvas.services.secrets import NAME, changed, check_environment

MAX_VALUE = 4000
MAX_PER_PROJECT = 500  # rows, every environment's values included
SECRET_LIKE = re.compile(r"(^|_)(API_KEY|KEY|TOKEN|SECRET|PASSWORD|PASSWD|PWD)$")


def _env_is(column: Any, environment: str | None) -> Any:
    return column.is_(None) if environment is None else column == environment


class VariableService:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def list(self, project_id: str) -> list[Variable]:
        rows = list((await self.s.scalars(select(Variable).where(Variable.project_id == project_id))).all())
        return sorted(rows, key=lambda r: (r.name, r.environment or ""))

    async def put(
        self, project_id: str, name: str, value: str, user_id: str | None, environment: str | None = None
    ) -> Variable:
        if not NAME.match(name):
            raise InvalidInput("variable names are UPPER_SNAKE_CASE, e.g. CRM_URL")
        if SECRET_LIKE.search(name):
            raise InvalidInput(
                f"'{name}' sounds like a key or password: keep it as a secret (Settings > Secrets), whose value is "
                "encrypted and hidden in every output; variables are shown to everyone in the project"
            )
        if len(value) > MAX_VALUE:
            raise InvalidInput(f"a variable holds at most {MAX_VALUE} characters")
        environment = check_environment(environment)
        row = await self.s.scalar(
            select(Variable).where(
                Variable.project_id == project_id, Variable.name == name, _env_is(Variable.environment, environment)
            )
        )
        if row is None:
            count = len((await self.s.scalars(select(Variable.id).where(Variable.project_id == project_id))).all())
            if count >= MAX_PER_PROJECT:
                raise InvalidInput(f"a project has at most {MAX_PER_PROJECT} variable values")
            row = Variable(
                id=new_id("pvr"), project_id=project_id, environment=environment, name=name, value=value,
                created_by=user_id,
            )  # fmt: skip
            self.s.add(row)
        else:
            row.value = value
        await changed(self.s, project_id)
        await self.s.commit()
        await self.s.refresh(row)
        return row

    async def delete(self, project_id: str, name: str, environment: str | None = None) -> None:
        environment = check_environment(environment)
        res: Any = await self.s.execute(
            delete(Variable).where(
                Variable.project_id == project_id, Variable.name == name, _env_is(Variable.environment, environment)
            )
        )
        if not res.rowcount:
            where = f" in {environment}" if environment else ""
            raise NotFound(f"variable '{name}'{where} not found")
        await changed(self.s, project_id)
        await self.s.commit()
