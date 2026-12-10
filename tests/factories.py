from apps.accounts.models import Employee


def make_employee(no="E001", name="王小明", password="Init-Pass-123", roles=(), must_change=False, **extra):
    extra.setdefault("email", f"{no.lower()}@example.com")
    emp = Employee.objects.create_employee(no, name, password=password, roles=roles, **extra)
    emp.must_change_password = must_change
    emp.save(update_fields=["must_change_password"])
    return emp
