from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from apps.accounts.models import Role
from apps.approval.models import Action, ApprovalStep, Stage
from apps.approval.workflow import (
    WorkflowError,
    approve,
    approvers_for,
    double_signers,
    pending_for,
    reject,
    withdraw,
)
from apps.leave.models import LeaveBalance, LeaveType, RequestStatus
from apps.leave.submission import submit_request
from tests.factories import make_employee

pytestmark = pytest.mark.django_db
TZ = ZoneInfo("Asia/Taipei")


@pytest.fixture
def org():
    hd = date(2020, 1, 2)
    return {
        "staff": make_employee("E001", "職員", hire_date=hd),
        "sub": make_employee("E002", "同事", hire_date=hd),
        "hr": make_employee("H001", "人事", roles=[Role.HR], hire_date=hd),
        "director": make_employee("D001", "總幹事", roles=[Role.DIRECTOR], hire_date=hd),
        "deputy": make_employee("V001", "副總", roles=[Role.DEPUTY], hire_date=hd),
    }


def submit(applicant, sub, day=7):
    lt = LeaveType.objects.get(code="personal")
    return submit_request(
        applicant,
        lt,
        datetime(2026, 12, day, 8, 0, tzinfo=TZ),
        datetime(2026, 12, day, 17, 30, tzinfo=TZ),
        sub,
        "私事",
    )


def personal(emp):
    return LeaveBalance.objects.get(employee=emp, year=2026, leave_type__code="personal")


# --- 正常流程 -----------------------------------------------------------


def test_full_four_stage_flow_commits_hours(org):
    req = submit(org["staff"], org["sub"])
    assert personal(org["staff"]).reserved_hours == 8

    req = approve(req, org["sub"])
    assert req.status == RequestStatus.PENDING_HR
    req = approve(req, org["hr"])
    assert req.status == RequestStatus.PENDING_DIRECTOR
    req = approve(req, org["director"], "准")
    assert req.status == RequestStatus.APPROVED

    bal = personal(org["staff"])
    assert (bal.reserved_hours, bal.used_hours, bal.remaining_hours) == (0, 8, 48)
    actions = list(req.steps.values_list("stage", "action"))
    assert actions == [
        (Stage.APPLICANT, Action.SUBMIT),
        (Stage.SUBSTITUTE, Action.APPROVE),
        (Stage.HR, Action.APPROVE),
        (Stage.DIRECTOR, Action.APPROVE),
    ]


# --- 退回與撤回 ---------------------------------------------------------


@pytest.mark.parametrize("stage_index", [0, 1, 2])
def test_reject_at_any_stage_ends_and_releases(org, stage_index):
    req = submit(org["staff"], org["sub"])
    signers = [org["sub"], org["hr"], org["director"]]
    for s in signers[:stage_index]:
        req = approve(req, s)
    req = reject(req, signers[stage_index], "人力不足")
    assert req.status == RequestStatus.REJECTED
    bal = personal(org["staff"])
    assert (bal.reserved_hours, bal.used_hours) == (0, 0)
    assert req.steps.last().comment == "人力不足"


def test_reject_requires_reason(org):
    req = submit(org["staff"], org["sub"])
    with pytest.raises(WorkflowError, match="請填寫原因"):
        reject(req, org["sub"], "  ")


def test_applicant_can_withdraw_before_approval(org):
    req = approve(submit(org["staff"], org["sub"]), org["sub"])
    req = withdraw(req, org["staff"])
    assert req.status == RequestStatus.WITHDRAWN
    assert personal(org["staff"]).reserved_hours == 0


def test_cannot_withdraw_after_approval(org):
    req = submit(org["staff"], org["sub"])
    for s in ("sub", "hr", "director"):
        req = approve(req, org[s])
    with pytest.raises(WorkflowError, match="銷假"):
        withdraw(req, org["staff"])


def test_only_applicant_can_withdraw(org):
    req = submit(org["staff"], org["sub"])
    with pytest.raises(WorkflowError, match="只有申請人"):
        withdraw(req, org["hr"])


def test_cannot_act_on_finished_request(org):
    req = withdraw(submit(org["staff"], org["sub"]), org["staff"])
    with pytest.raises(WorkflowError, match="不在簽核中"):
        approve(req, org["sub"])


# --- 權限 ---------------------------------------------------------------


def test_wrong_person_cannot_sign(org):
    req = submit(org["staff"], org["sub"])
    for who in ("hr", "director", "deputy", "staff"):
        with pytest.raises(WorkflowError, match="不是這一關的簽核人"):
            approve(req, org[who])
    req = approve(req, org["sub"])
    with pytest.raises(WorkflowError):
        approve(req, org["director"])  # 不能跳關


def test_pending_lists_per_role(org):
    req = submit(org["staff"], org["sub"])
    assert list(pending_for(org["sub"])) == [req]
    assert not pending_for(org["hr"]).exists()
    approve(req, org["sub"])
    assert list(pending_for(org["hr"])) == [req]
    assert not pending_for(org["sub"]).exists()
    approve(req, org["hr"])
    assert list(pending_for(org["director"])) == [req]
    assert not pending_for(org["deputy"]).exists()


# --- 副總代簽 -----------------------------------------------------------


def test_hr_own_leave_is_confirmed_by_deputy(org):
    req = approve(submit(org["hr"], org["sub"]), org["sub"])
    assert set(approvers_for(req)) == {org["deputy"]}
    assert not pending_for(org["hr"]).exists()
    assert list(pending_for(org["deputy"])) == [req]
    req = approve(req, org["deputy"])
    assert req.steps.last().on_behalf is True
    assert req.status == RequestStatus.PENDING_DIRECTOR
    req = approve(req, org["director"])
    assert req.status == RequestStatus.APPROVED


def test_director_own_leave_is_approved_by_deputy(org):
    req = submit(org["director"], org["sub"])
    req = approve(approve(req, org["sub"]), org["hr"])
    assert set(approvers_for(req)) == {org["deputy"]}
    req = approve(req, org["deputy"])
    assert req.status == RequestStatus.APPROVED
    assert req.steps.last().on_behalf is True


def test_deputy_own_leave_follows_normal_flow(org):
    req = submit(org["deputy"], org["sub"])
    req = approve(approve(approve(req, org["sub"]), org["hr"]), org["director"])
    assert req.status == RequestStatus.APPROVED


def test_deputy_as_substitute_can_sign_twice_and_is_flagged(org):
    req = submit(org["hr"], org["deputy"])
    req = approve(req, org["deputy"])  # 代理人
    req = approve(req, org["deputy"])  # 代簽人事確認
    assert double_signers(req) == {org["deputy"].pk}


def test_normal_flow_has_no_double_signers(org):
    req = submit(org["staff"], org["sub"])
    for s in ("sub", "hr", "director"):
        req = approve(req, org[s])
    assert double_signers(req) == set()


# --- 稽核紀錄不可改 -----------------------------------------------------


def test_steps_are_append_only(org):
    req = submit(org["staff"], org["sub"])
    step = ApprovalStep.objects.get(request=req)
    step.comment = "竄改"
    with pytest.raises(PermissionError):
        step.save()
    with pytest.raises(PermissionError):
        step.delete()


def test_menstrual_overflow_commits_to_sick(org):
    f = make_employee("E050", gender="F", hire_date=date(2020, 1, 2))
    lt = LeaveType.objects.get(code="menstrual")
    reqs = []
    for m, d in [(9, 7), (10, 5), (11, 2), (12, 7)]:
        reqs.append(
            submit_request(
                f,
                lt,
                datetime(2026, m, d, 8, tzinfo=TZ),
                datetime(2026, m, d, 17, 30, tzinfo=TZ),
                org["sub"],
                "x",
            )
        )
    last = reqs[-1]
    for s in ("sub", "hr", "director"):
        last = approve(last, org[s])
    sick = LeaveBalance.objects.get(employee=f, year=2026, leave_type__code="sick")
    assert (sick.reserved_hours, sick.used_hours) == (0, 8)
