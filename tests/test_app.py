from datetime import date, timedelta

import pytest

from app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db"),
                      "SECRET_KEY": "test"})
    return app.test_client()


def register(client, email="john@example.com", password="secret123"):
    return client.post("/register", data={
        "name": "John Doe", "email": email, "phone": "123",
        "password": password, "confirm_password": password}, follow_redirects=True)


def login(client, email="john@example.com", password="secret123"):
    return client.post("/login", data={"email": email, "password": password},
                       follow_redirects=True)


def future_date():
    return (date.today() + timedelta(days=3)).isoformat()


def book(client, time="10:00"):
    return client.post("/book", data={
        "doctor_id": "1", "appointment_date": future_date(),
        "appointment_time": time, "reason": "Checkup"}, follow_redirects=True)


def test_home_page(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"MediCare" in r.data


def test_register_and_login(client):
    assert b"Registration successful" in register(client).data
    assert b"Welcome back" in login(client).data


def test_duplicate_registration(client):
    register(client)
    assert b"already registered" in register(client).data


def test_wrong_password(client):
    register(client)
    assert b"Invalid email or password" in login(client, password="wrong").data


def test_dashboard_requires_login(client):
    r = client.get("/dashboard")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_book_view_and_cancel(client):
    register(client)
    login(client)
    assert b"Appointment booked successfully" in book(client).data
    assert b"Dr. Sarah Johnson" in client.get("/appointments").data
    assert b"Appointment cancelled" in client.post("/cancel/1", follow_redirects=True).data


def test_double_booking_blocked(client):
    register(client)
    login(client)
    book(client)
    assert b"already booked" in book(client).data


def test_past_date_rejected(client):
    register(client)
    login(client)
    r = client.post("/book", data={
        "doctor_id": "1", "appointment_date": "2000-01-01",
        "appointment_time": "10:00"}, follow_redirects=True)
    assert b"in the past" in r.data


def test_admin_access(client):
    register(client)
    login(client)
    assert client.get("/admin").status_code == 302  # patient blocked
    client.get("/logout")
    r = login(client, "admin@clinic.com", "Admin@123")
    assert b"Admin Dashboard" in r.data
