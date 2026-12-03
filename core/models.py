import uuid
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.conf import settings

class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN="ADMIN","Administrator"
        TEACHER="TEACHER","Class Teacher"
    role=models.CharField(max_length=12,choices=Role.choices,default=Role.TEACHER)
    def __str__(self):
        return self.get_full_name() or self.username

class SchoolClass(models.Model):
    name=models.CharField(max_length=40,unique=True)
    sort_order=models.PositiveSmallIntegerField(default=0)
    active=models.BooleanField(default=True)
    class Meta:
        ordering=["sort_order","name"]
        verbose_name="Class"
    def __str__(self): return self.name

class AcademicYear(models.Model):
    name=models.CharField(max_length=9,unique=True)
    start_date=models.DateField(null=True,blank=True)
    end_date=models.DateField(null=True,blank=True)
    current=models.BooleanField(default=False)
    archived=models.BooleanField(default=False)
    class Meta: ordering=["-name"]
    def save(self,*args,**kwargs):
        if self.current:
            AcademicYear.objects.exclude(pk=self.pk).update(current=False)
        super().save(*args,**kwargs)
    def __str__(self): return self.name

class Student(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    full_name=models.CharField(max_length=180,db_index=True)
    created_at=models.DateTimeField(auto_now_add=True)
    def __str__(self): return self.full_name

class Enrollment(models.Model):
    student=models.ForeignKey(Student,on_delete=models.PROTECT,related_name="enrollments")
    school_class=models.ForeignKey(SchoolClass,on_delete=models.PROTECT,related_name="enrollments")
    academic_year=models.ForeignKey(AcademicYear,on_delete=models.PROTECT,related_name="enrollments")
    parent_email=models.EmailField()
    second_parent_email=models.EmailField(blank=True)
    active=models.BooleanField(default=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["student","academic_year"],name="unique_student_year")]
        ordering=["student__full_name"]
    def __str__(self): return f"{self.student.full_name} · {self.school_class} · {self.academic_year}"

class TeacherAssignment(models.Model):
    teacher=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="assignments")
    school_class=models.ForeignKey(SchoolClass,on_delete=models.PROTECT)
    academic_year=models.ForeignKey(AcademicYear,on_delete=models.PROTECT)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["teacher","school_class","academic_year"],name="unique_teacher_assignment")]
    def __str__(self): return f"{self.teacher} · {self.school_class} · {self.academic_year}"

def report_path(instance,filename):
    return f"reports/{instance.enrollment.academic_year.name}/{instance.enrollment.school_class.name}/{instance.enrollment.student.id}/{filename}"

class AcademicReport(models.Model):
    class Status(models.TextChoices):
        REVIEW="REVIEW","Pending review"
        VERIFIED="VERIFIED","Verified"
        FLAGGED="FLAGGED","Needs manual review"
    enrollment=models.ForeignKey(Enrollment,on_delete=models.PROTECT,related_name="reports")
    pdf=models.FileField(upload_to=report_path)
    original_filename=models.CharField(max_length=255)
    extracted_name=models.CharField(max_length=180,blank=True)
    status=models.CharField(max_length=12,choices=Status.choices,default=Status.REVIEW)
    notes=models.TextField(blank=True)
    uploaded_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    uploaded_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=["-uploaded_at"]
    def __str__(self): return f"{self.enrollment.student} report"

class EmailBatch(models.Model):
    class Status(models.TextChoices):
        DRAFT="DRAFT","Draft"
        SENDING="SENDING","Sending"
        COMPLETE="COMPLETE","Completed"
        PARTIAL="PARTIAL","Partially sent"
        FAILED="FAILED","Failed"
    academic_year=models.ForeignKey(AcademicYear,on_delete=models.PROTECT)
    school_class=models.ForeignKey(SchoolClass,on_delete=models.PROTECT)
    initiated_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    subject=models.CharField(max_length=200)
    message=models.TextField()
    status=models.CharField(max_length=12,choices=Status.choices,default=Status.DRAFT)
    created_at=models.DateTimeField(auto_now_add=True)
    completed_at=models.DateTimeField(null=True,blank=True)
    def __str__(self): return f"{self.school_class} · {self.academic_year} · {self.created_at:%d %b %Y}"

class EmailLog(models.Model):
    class Status(models.TextChoices):
        PENDING="PENDING","Pending"
        SENT="SENT","Sent to mail server"
        FAILED="FAILED","Failed"
    batch=models.ForeignKey(EmailBatch,on_delete=models.CASCADE,related_name="logs")
    report=models.ForeignKey(AcademicReport,on_delete=models.PROTECT)
    student_name=models.CharField(max_length=180)
    recipient=models.EmailField()
    status=models.CharField(max_length=10,choices=Status.choices,default=Status.PENDING)
    error=models.TextField(blank=True)
    sent_at=models.DateTimeField(null=True,blank=True)
    def __str__(self): return f"{self.student_name} → {self.recipient} ({self.status})"

class AuditEvent(models.Model):
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    action=models.CharField(max_length=100)
    details=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=["-created_at"]
    def __str__(self): return f"{self.action} · {self.created_at:%Y-%m-%d %H:%M}"
