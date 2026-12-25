import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { EnquiryForm, validate } from "@/components/workspace/enquiry-form";
import { HttpFailure, mount, requests, serve } from "./setup";

const EMPTY = { name: "", phone: "", email: "", service: "", budget: "", location: "", preferred_contact_time: "", message: "" };
const receipt = { lead_id: "l1", lead: "LEAD-1001", run_id: "r1", new_lead: true };
const posts = () => requests.filter((r) => r.route === "POST /enquiries");
const keyOf = (i: number) => (posts()[i].init.headers as Record<string, string>)["Idempotency-Key"];

beforeEach(() => serve({ "GET /enquiries/form": { business_name: "Mehta Homes", services: ["Rentals"], consent_wording: "I agree to a call.", demo: null } }));

async function fill() {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Full name"), "Rahul Sharma");
  await user.type(screen.getByLabelText("Phone"), "98765 43210");
  await user.type(screen.getByLabelText("Message"), "2BHK in Vadodara");
  return user;
}

it("explains what is missing", () => {
  expect(Object.keys(validate(EMPTY, false)).sort()).toEqual(["message", "name", "phone"]);
  expect(validate({ ...EMPTY, name: "Rahul", email: "a@b.co", message: "Hello there" }, true)).toEqual({ phone: "Add a phone number to get a call" });
  expect(validate({ ...EMPTY, name: "Rahul", email: "a@b.co", message: "Hello there" }, false)).toEqual({});
});

it("does not send an invalid form", async () => {
  mount(<EnquiryForm onSubmitted={vi.fn()} />);
  await userEvent.click(await screen.findByRole("button", { name: "Submit enquiry" }));
  expect(screen.getByText("Enter your name")).toBeVisible();
  expect(posts()).toHaveLength(0);
});

it("sends consent as given and shows the lead the server created", async () => {
  serve({ "POST /enquiries": receipt });
  const done = vi.fn();
  mount(<EnquiryForm onSubmitted={done} />);
  const user = await fill();
  await user.click(screen.getByRole("button", { name: "Submit enquiry" }));
  expect(await screen.findByText("LEAD-1001")).toBeVisible();
  expect(JSON.parse(posts()[0].init.body as string)).toMatchObject({ name: "Rahul Sharma", consent_to_call: false });
  expect(done).toHaveBeenCalledWith(receipt);
});

it("retries a failed submission with the same key, and keeps what was typed", async () => {
  serve({ "POST /enquiries": () => new HttpFailure(503, { detail: "Database unavailable" }) });
  mount(<EnquiryForm onSubmitted={vi.fn()} />);
  const user = await fill();
  await user.click(screen.getByRole("button", { name: "Submit enquiry" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Database unavailable");
  expect(screen.getByLabelText("Full name")).toHaveValue("Rahul Sharma");
  serve({ "POST /enquiries": receipt });
  await user.click(screen.getByRole("button", { name: "Submit enquiry" }));
  await screen.findByText("LEAD-1001");
  expect(keyOf(0)).toBe(keyOf(1));
});

it("shows the server's own field errors", async () => {
  serve({ "POST /enquiries": new HttpFailure(422, { detail: "Enter a valid phone number, including the country code", fields: { phone: "Enter a valid phone number, including the country code" } }) });
  mount(<EnquiryForm onSubmitted={vi.fn()} />);
  await (await fill()).click(screen.getByRole("button", { name: "Submit enquiry" }));
  await screen.findByRole("alert");
  expect(screen.getByLabelText("Phone")).toHaveAttribute("aria-invalid", "true");
});
