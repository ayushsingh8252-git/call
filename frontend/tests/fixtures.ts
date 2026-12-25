import type { CallDetail, Email, LeadDetail, LiveEvent, Run } from "@/lib/types";

const at = "2026-12-24T06:00:00+00:00";
export const event = (id: number, message = `event ${id}`): LiveEvent => ({ id, type: "test", status: "completed", message, result: {}, run_id: "r1", lead_id: "l1", created_at: at });

export const run: Run = {
  id: "r1", lead_id: "l1", lead: "LEAD-1001", lead_name: "Rahul Sharma", temperature: "HOT", source: "website_form", title: "Enquiry", state: "WAITING_FOR_CONFIGURATION",
  paused: false, wait_reason: "Waiting for Sarvam configuration", error: null, created_at: at, finished_at: null,
  steps: [
    { key: "received", label: "Enquiry received", status: "completed" },
    { key: "eligibility", label: "Checking call eligibility", status: "completed", checks: [{ label: "Consent to call", ok: true, detail: "Recorded" }, { label: "Voice provider", ok: false, detail: "Waiting for Sarvam configuration" }] },
    { key: "call", label: "Voice call", status: "waiting_config", detail: "Waiting for Sarvam configuration" },
    { key: "handover", label: "Human handover", status: "pending" },
  ],
  events: [event(1, "Website enquiry received")],
};

export const email: Email = {
  id: "e1", from_name: "Rahul Sharma", from_email: "rahul@example.com", subject: "Looking for a 2BHK", snippet: "I am looking", received_at: at, is_read: false,
  processing_status: "processed", relevance: "enquiry", relevance_reason: "Asks about a property", lead_id: "l1", lead: "LEAD-1001", temperature: "HOT", is_demo: false, has_attachments: false,
  body_text: "<img src=x onerror=alert(1)> Hello", recipients: ["hello@mehta.example"], attachments: [],
};

export const lead: LeadDetail = {
  id: "l1", public_id: "LEAD-1001", name: "Rahul Sharma", email: "rahul@example.com", phone: "+919876543210", source: "website_form", service: "Apartment purchase", budget: "₹45 lakh",
  location: "Vadodara", preferred_contact_time: null, enquiry: "2BHK please", intent: "buy_property", temperature: "HOT", summary: "Wants a 2BHK", next_action: null, status: "qualified",
  owner_id: null, is_demo: false, created_at: at, consent: { granted: true, method: "website_form", wording: "I agree", created_at: at }, opted_out: false,
  analysis: { temperature: "HOT", model_temperature: "HOT", confidence: 0.91, intent: "buy_property", summary: "Wants a 2BHK in Vadodara", missing_information: ["Purchase timeline"], recommended_action: "CALL_IF_ELIGIBLE", call_brief: "Ask about timing", explanation: "Specific need", policy_notes: [], model: "gemini-helium", prompt_version: "v1", created_at: at },
  enquiries: [{ id: "q1", source: "website_form", message: "2BHK please", payload: {}, email_id: null, created_at: at }], emails: [], runs: [run], events: [event(1, "Website enquiry received")], calls: [], follow_ups: [], handovers: [],
};

export const failedCall: CallDetail = {
  id: "c1", lead_id: "l1", lead: "LEAD-1001", lead_name: "Rahul Sharma", phone: "+91 ••••• ••210", provider: "sarvam", provider_call_id: null, status: "failed", attempt_number: 1, initiated_at: at, ended_at: at,
  duration_seconds: null, outcome: null, error: "The Sarvam API key is not authorised for this workspace.", created_at: at, recording_available: false, transcript_available: false,
  brief: "Confirm the budget", summary: null, transcript: null, events: [{ id: "v1", type: "created", message: "Call request created", created_at: at }],
};
