"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { UsernameField } from "@/components/auth/UsernameField";
import { Button } from "@/components/ui/button";
import {
	Field,
	FieldDescription,
	FieldGroup,
	FieldLabel,
} from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { useAuth } from "./auth/AuthContext";
import { authHref, useAuthReturn } from "./auth/auth-navigation";

export function SignupForm({
	className,
	...props
}: React.ComponentProps<"div">) {
	const [email, setEmail] = useState("");
	const [password, setPassword] = useState("");
	const [confirmation, setConfirmation] = useState("");
	const [submitting, setSubmitting] = useState(false);

	const { user, registerAction, loading } = useAuth();
	const returnTo = useAuthReturn(!loading && Boolean(user));

	const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
		e.preventDefault();
		if (loading || submitting) return;
		if (password.length < 8 || password !== confirmation) {
			toast.error(
				password.length < 8
					? "Password must be at least 8 characters long."
					: "Passwords do not match.",
			);
			return;
		}
		const username = String(
			new FormData(e.currentTarget).get("username") ?? "",
		);
		setSubmitting(true);
		try {
			await registerAction({ email, password, username });
		} catch (error) {
			toast.error(error instanceof Error ? error.message : "Signup failed");
		} finally {
			setSubmitting(false);
		}
	};
	return (
		<div className={cn("space-y-5", className)} {...props}>
			<form onSubmit={handleSubmit}>
				<FieldGroup className="gap-5">
					<UsernameField />
					<Field className="gap-2">
						<FieldLabel htmlFor="email">Email</FieldLabel>
						<Input
							id="email"
							name="email"
							autoComplete="email"
							type="email"
							className="h-11 rounded-lg"
							onChange={(e) => setEmail(e.target.value)}
							required
						/>
					</Field>
					<Field className="gap-2">
						<FieldLabel htmlFor="password">Password</FieldLabel>
						<Input
							id="password"
							name="password"
							autoComplete="new-password"
							type="password"
							className="h-11 rounded-lg"
							minLength={8}
							aria-describedby="password-hint"
							onChange={(e) => setPassword(e.target.value)}
							required
						/>
						<FieldDescription id="password-hint">
							Use at least 8 characters.
						</FieldDescription>
					</Field>
					<Field className="gap-2">
						<FieldLabel htmlFor="confirm-password">Confirm password</FieldLabel>
						<Input
							id="confirm-password"
							name="confirm-password"
							type="password"
							autoComplete="new-password"
							className="h-11 rounded-lg"
							minLength={8}
							value={confirmation}
							onChange={(e) => setConfirmation(e.target.value)}
							required
						/>
					</Field>
					<Button
						className="h-11 w-full rounded-lg bg-indigo-600 text-white hover:bg-indigo-700"
						type="submit"
						disabled={loading || submitting}
					>
						{submitting ? "Creating account…" : "Create account"}
					</Button>
				</FieldGroup>
			</form>
			<FieldDescription>
				Already have an account?{" "}
				<Link
					className="font-semibold text-brand"
					href={authHref("/login", returnTo)}
				>
					Sign in
				</Link>
			</FieldDescription>
		</div>
	);
}
