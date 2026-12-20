from django.urls import path

from . import admin_views, views

urlpatterns = [
    path('posts/', views.PostList.as_view()),
    path('posts/<int:pk>/', views.PostDetail.as_view()),
    path('posts/<int:pk>/cancel/', views.PostCancel.as_view()),
    path('posts/<int:pk>/responses/', views.PostResponses.as_view()),
    path('posts/<int:pk>/answer/', views.DirectRequestAnswer.as_view()),
    path('responses/mine/', views.MyResponses.as_view()),
    path('responses/<int:pk>/withdraw/', views.ResponseWithdraw.as_view()),
    path('responses/<int:pk>/accept/', views.ResponseAccept.as_view()),
    path('tutors/<int:pk>/requests/', views.DirectRequestCreate.as_view()),
    path('requests/incoming/', views.IncomingRequests.as_view()),
    path('sessions/mine/', views.MySessions.as_view()),
    path('sessions/<int:pk>/timeline/', views.SessionTimeline.as_view()),
    path('sessions/<int:pk>/cancel/', views.SessionCancel.as_view()),
    path('sessions/<int:pk>/confirm/', views.SessionConfirm.as_view()),
    path('sessions/<int:pk>/attendance/', views.SessionAttendance.as_view()),
    path('attendance/mine/', views.MyAttendance.as_view()),
    path('attendance/reports/<int:pk>/appeal/', views.AttendanceAppealCreate.as_view()),
    path('sessions/<int:pk>/messages/', views.SessionMessages.as_view()),
    path('posts/<int:pk>/leave/', views.OfferLeave.as_view()),
    path('posts/<int:pk>/waitlist/', views.OfferWaitlist.as_view()),
    path('waitlist/mine/', views.MyWaitlist.as_view()),
    path('favorites/offers/', views.FavoriteOffers.as_view()),
    path('admin/synthetic-data/', admin_views.SyntheticData.as_view()),
    path('admin/metrics/', admin_views.Metrics.as_view()),
    path('admin/timeline/', admin_views.Timeline.as_view()),
    path('admin/timeline/posts/', admin_views.TimelinePosts.as_view()),
    path('admin/attendance-appeals/', admin_views.AttendanceAppealList.as_view()),
    path('admin/attendance-appeals/<int:pk>/resolve/', admin_views.AttendanceAppealResolve.as_view()),
]
