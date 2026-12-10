from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


class Role(models.TextChoices):
    HR = "hr", "人事"
    DIRECTOR = "director", "總幹事"
    DEPUTY = "deputy", "副總"
    ADMIN = "admin", "系統管理員"


class Gender(models.TextChoices):
    FEMALE = "F", "女"
    MALE = "M", "男"


class EmployeeManager(UserManager):
    def create_employee(self, employee_no, name, password=None, roles=(), **extra):
        user = self.create_user(username=employee_no, password=password, name=name, **extra)
        for role in roles:
            EmployeeRole.objects.create(employee=user, role=role)
        if roles:
            from .services import sync_hr_access

            sync_hr_access(user)
        return user

    def create_superuser(self, username, email=None, password=None, **extra):
        # 以指令建立的管理員自行設定密碼，不必再強制改密碼
        extra.setdefault("must_change_password", False)
        return super().create_superuser(username, email, password, **extra)


class Employee(AbstractUser):
    """職員帳號。登入帳號（username）即員工編號。"""

    # 不使用 AbstractUser 的姓 / 名欄位，改用單一姓名欄
    first_name = None
    last_name = None

    name = models.CharField("姓名", max_length=50)
    department = models.CharField("單位", max_length=50, blank=True)
    gender = models.CharField("性別", max_length=1, choices=Gender.choices, blank=True)
    hire_date = models.DateField("到職日", null=True, blank=True)
    seniority_start_date = models.DateField(
        "年資起算日", null=True, blank=True, help_text="休假年資起算日；未填則以到職日計算。"
    )
    must_change_password = models.BooleanField("下次登入須改密碼", default=True)

    REQUIRED_FIELDS = ["name", "email"]

    objects = EmployeeManager()

    class Meta:
        verbose_name = "職員"
        verbose_name_plural = "職員"
        ordering = ["username"]

    def __str__(self):
        return f"{self.name}（{self.username}）"

    @property
    def employee_no(self) -> str:
        return self.username

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name

    def role_set(self) -> set[str]:
        if not hasattr(self, "_role_cache"):
            self._role_cache = set(self.roles.values_list("role", flat=True))
        return self._role_cache

    def has_role(self, role: str) -> bool:
        return role in self.role_set()

    @property
    def is_hr(self) -> bool:
        return self.has_role(Role.HR)

    @property
    def can_view_reports(self) -> bool:
        return self.is_superuser or bool(self.role_set() & {Role.HR, Role.DIRECTOR, Role.DEPUTY, Role.ADMIN})

    @property
    def role_labels(self) -> list[str]:
        return [Role(r).label for r in sorted(self.role_set())] or ["一般職員"]


class EmployeeRole(models.Model):
    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name="roles", verbose_name="職員"
    )
    role = models.CharField("角色", max_length=20, choices=Role.choices)

    class Meta:
        verbose_name = "角色"
        verbose_name_plural = "角色"
        constraints = [models.UniqueConstraint(fields=["employee", "role"], name="unique_employee_role")]

    def __str__(self):
        return f"{self.employee.name}：{self.get_role_display()}"
