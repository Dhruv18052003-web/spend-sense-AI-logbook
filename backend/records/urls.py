from django.urls import path

from .views import CategoryListView, RecordDetailView, RecordListView

urlpatterns = [
    path("", RecordListView.as_view(), name="record-list"),
    path("categories/", CategoryListView.as_view(), name="record-categories"),
    path("<int:pk>/", RecordDetailView.as_view(), name="record-detail"),
]
