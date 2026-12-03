from django.core.management.base import BaseCommand
from core.models import SchoolClass
class Command(BaseCommand):
    help="Create the ten Datus class groups if they do not already exist."
    def handle(self,*args,**options):
        names=["Blueberry","Sunflower","Cherry","Olive","Y1","Y2","Y3","Y4","Y5","Y6"]
        for index,name in enumerate(names,1):
            SchoolClass.objects.get_or_create(name=name,defaults={"sort_order":index})
        self.stdout.write(self.style.SUCCESS("Datus classes are ready."))
