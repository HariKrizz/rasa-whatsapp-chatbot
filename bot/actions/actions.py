from datetime import datetime

import requests
from typing import Any, Dict, List, Text

from rasa_sdk import FormValidationAction, Action, Tracker  # type: ignore
from rasa_sdk.events import SlotSet  # type: ignore
from rasa_sdk.executor import CollectingDispatcher  # type: ignore
from rasa_sdk.types import DomainDict  # type: ignore

from utilities.utils import (
    check_doctor_availability,
    fetch_specialties,
    parse_appointment_date,
    parse_appointment_time,
    resolve_specialty,
)

DJANGO_API_BASE = "http://host.docker.internal:8000/api"


class ActionSubmitAppointment(Action):
    """Validates collected appointment slots and saves the booking via the Django API."""

    def name(self) -> Text:
        return "action_submit_appointment"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        # Validate and normalize the appointment date
        parsed_date = parse_appointment_date(tracker.get_slot("appointment_date"))
        if not parsed_date:
            dispatcher.utter_message(
                text=(
                    "Sorry, I can't book an appointment with that date. "
                    "Please provide today's date or a future date."
                )
            )
            return [SlotSet("appointment_date", None)]

        # Validate and normalize the appointment time (24-hour HH:MM)
        parsed_time = parse_appointment_time(tracker.get_slot("appointment_time"))
        if not parsed_time:
            dispatcher.utter_message(
                text=(
                    "I couldn't understand that time. "
                    "Please enter a valid time (for example, 10:30 AM or 4:15)."
                )
            )
            return [SlotSet("appointment_time", None)]

        # Resolve raw specialty input (e.g., "2" -> "dermatologist")
        raw_specialty_data = tracker.get_slot("doctor_specialty")
        specialty = resolve_specialty(raw_specialty_data) if raw_specialty_data else None
        if not specialty:
            dispatcher.utter_message(
                text=(
                    "Sorry, that isn't a valid department option. "
                    "Please reply with a number from the list."
                )
            )
            return [SlotSet("doctor_specialty", None)]

        # Verify the requested time falls within an available doctor's shift
        is_available, error_message = check_doctor_availability(specialty, parsed_time)
        if not is_available:
            dispatcher.utter_message(text=error_message)
            return [SlotSet("appointment_time", None)]

        # Build payload and submit booking to Django
        patient_name = tracker.get_slot("patient_name")
        payload = {
            "patient_name": patient_name,
            "doctor_specialty": specialty,
            "appointment_date": parsed_date,
            "appointment_time": parsed_time,
        }

        try:
            resp = requests.post(
                f"{DJANGO_API_BASE}/appointments/",
                json=payload,
                timeout=5,
            )
            if resp.ok:
                print(f"[SAVED TO DB] {resp.json()}", flush=True)
                display_time = datetime.strptime(parsed_time, "%H:%M").strftime("%I:%M %p").lstrip("0")
                dispatcher.utter_message(
                    text=(
                        f"Thanks, {patient_name}! Your appointment with {specialty} "
                        f"is confirmed for {parsed_date} at {display_time}."
                    )
                )
                return []

            print(f"[BOOKING ERROR] {resp.status_code}: {resp.text}", flush=True)
            print(f"[SENT PAYLOAD] {payload}", flush=True)
            dispatcher.utter_message(
                text="Sorry, I couldn't save your appointment right now. Please try again."
            )
            return []

        except requests.RequestException as e:
            print(f"[BOOKING ERROR] {e}", flush=True)
            dispatcher.utter_message(
                text="Sorry, I couldn't save your appointment right now. Please try again."
            )
            return []


class ActionResetAppointmentSlots(Action):
    """Resets all appointment-related slots to None after a booking is confirmed or cancelled."""

    def name(self) -> Text:
        return "action_reset_appointment_slots"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        return [
            SlotSet("doctor_specialty", None),
            SlotSet("appointment_date", None),
            SlotSet("appointment_time", None),
            SlotSet("patient_name", None),
        ]


class ActionListDoctors(Action):
    """Lists doctors filtered by specialty, or all available doctors if no specialty is given."""

    def name(self) -> Text:
        return "action_list_doctors"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        raw_specialty = tracker.get_slot("doctor_specialty")
        specialty = resolve_specialty(raw_specialty) if raw_specialty else None

        if raw_specialty and not specialty:
            dispatcher.utter_message(
                text=(
                    "I couldn't match that department, \
                    so here are all available doctors instead:"
                )
            )
            specialty = None  # Reset specialty to None to fetch all doctors

        params = {"specialty": specialty} if specialty else {}
        try:
            resp = requests.get(
                f"{DJANGO_API_BASE}/doctors/",
                params=params,
                timeout=5,
            )
            resp.raise_for_status()
            doctors = resp.json()
        except requests.RequestException as e:
            print(f"[LIST DOCTORS ERROR] {e}", flush=True)
            dispatcher.utter_message(
                text="Sorry, I couldn't fetch the doctor list right now. Please try again."
            )
            return []

        if not doctors:
            msg = (
                f"Sorry, I couldn't find any {specialty} doctors."
                if specialty
                else "Sorry, no doctors are listed right now."
            )
            dispatcher.utter_message(text=msg)
            return []

        lines = [
            f"- {doc['name']} ({doc['specialty']}) — {doc['timings']}"
            for doc in doctors
        ]
        dispatcher.utter_message(
            text="Here are the available doctors:\n" + "\n".join(lines)
        )
        return []


class ActionAskDoctorSpecialty(Action):
    """Fetches live departments from Django and displays a numbered menu for selection."""

    def name(self) -> Text:
        return "action_ask_doctor_specialty"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        specialties = fetch_specialties()
        if not specialties:
            dispatcher.utter_message(
                text="Sorry, I couldn't load the department list right now. Please try again."
            )
            return []

        menu = "\n".join(
            f"{idx}. {spec['name']}" for idx, spec in enumerate(specialties, start=1)
        )
        dispatcher.utter_message(
            text=f"Please choose a department by replying with its number:\n{menu}"
        )
        return []

class ValidateAppointmentForm(FormValidationAction):
    """
    Validates and normalizes slots for 'appointment_form' during the form loop.

    Note: Uses FormValidationAction (not Action) because Rasa automatically
    calls each `validate_<slot_name>` method right after a user fills that slot.
    Invalid inputs are rejected on the spot and reset to None so the bot re-asks.
    """
    def name(self) -> Text:
        return "validate_appointment_form"

    def _validate(
        self,
        slot_name: Text,
        slot_value: Any,
        parser,
        error_msg: Text,
        dispatcher: CollectingDispatcher,
    ) -> Dict[Text, Any]:
        result = parser(str(slot_value))
        if not result:
            dispatcher.utter_message(text=error_msg)
            return {slot_name: None}
        return {slot_name: result}

    def validate_doctor_specialty(self, slot_value, dispatcher, tracker, domain):
        return self._validate(
            "doctor_specialty",
            slot_value,
            resolve_specialty,
            "Sorry, I couldn't recognise that department. Please pick a valid option or reply with its number.",
            dispatcher,
        )

    def validate_appointment_date(self, slot_value, dispatcher, tracker, domain):
        return self._validate(
            "appointment_date",
            slot_value,
            parse_appointment_date,
            "I couldn't understand that date (or it's in the past). Please enter a valid future date like 'tomorrow', 'Monday', or '2026-12-25'.",
            dispatcher,
        )

    def validate_appointment_time(self, slot_value, dispatcher, tracker, domain):
        return self._validate(
            "appointment_time",
            slot_value,
            parse_appointment_time,
            "I couldn't understand that time. Please enter a valid time like '10:30 AM', '4 PM', or '16:15'.",
            dispatcher,
        )