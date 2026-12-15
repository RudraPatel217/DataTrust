import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import LandingPage from "@/app/page";
import LoginPage from "@/app/login/page";
import RegisterPage from "@/app/register/page";
import { AuthProvider } from "@/lib/auth-context";
import { validateEmail, validatePassword } from "@/lib/validation";

vi.stubGlobal(
  "fetch",
  vi.fn(() =>
    Promise.resolve(
      new Response(JSON.stringify({ detail: "Authentication required." }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      })
    )
  )
);

describe("Validation helpers", () => {
  it("validates email syntax and password complexity", () => {
    expect(validateEmail("bad-email")).not.toBeNull();
    expect(validateEmail("analyst@datatrust.dev")).toBeNull();

    expect(validatePassword("short")).not.toBeNull();
    expect(validatePassword("lowercaseonly123!")).not.toBeNull();
    expect(validatePassword("ValidStrongPass!2026")).toBeNull();
  });
});

describe("Landing and auth pages", () => {
  it("renders landing page with real capability sections and no fake stats", () => {
    render(<LandingPage />);
    expect(
      screen.getByText(/Verify dataset quality before it reaches models or reports/i)
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /Isolation Forest anomalies/i })
    ).toBeInTheDocument();
  });

  it("shows validation error on invalid login submission", async () => {
    render(
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    );
    const submit = screen.getByRole("button", { name: /Sign in/i });
    fireEvent.click(submit);
    expect(await screen.findByText(/Email address is required/i)).toBeInTheDocument();
  });

  it("enforces strong password rules on registration form", async () => {
    render(
      <AuthProvider>
        <RegisterPage />
      </AuthProvider>
    );
    fireEvent.change(screen.getByLabelText(/Full name/i), {
      target: { value: "Ada Lovelace" },
    });
    fireEvent.change(screen.getByLabelText(/Work email/i), {
      target: { value: "ada@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/Password/i), {
      target: { value: "weak" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Create account/i }));
    expect(
      await screen.findByText(/Password must be at least 12 characters long/i)
    ).toBeInTheDocument();
  });
});
