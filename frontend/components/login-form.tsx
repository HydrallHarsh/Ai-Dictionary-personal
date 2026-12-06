"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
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

export function LoginForm({
	className,
	...props
}: React.ComponentProps<"div">) {
	const [submitting, setLoad] = useState(false);

	const { user, loginAction, loading } = useAuth();
	const returnTo = useAuthReturn(!loading && Boolean(user));

	async function handleLoginSubmit(e: React.FormEvent<HTMLFormElement>) {
		e.preventDefault();
		if (loading || submitting) return;
		setLoad(true);

		const form = new FormData(e.currentTarget);
		const identifier = String(form.get("identifier") ?? "").trim();
		const password = String(form.get("password") ?? "");

		try {
			await loginAction(identifier, password);
		} catch (error) {
			toast.error(error instanceof Error ? error.message : "Login failed");
		} finally {
			setLoad(false);
		}
	}

	return (
		<div className={cn("space-y-5", className)} {...props}>
			<form onSubmit={handleLoginSubmit}>
				<FieldGroup className="gap-5">
					<Field className="gap-2">
						<FieldLabel htmlFor="identifier">Username or email</FieldLabel>
						<Input
							id="identifier"
							name="identifier"
							autoComplete="username"
							autoCapitalize="none"
							spellCheck={false}
							type="text"
							className="h-11 rounded-lg"
							required
						/>
					</Field>
					<Field className="gap-2">
						<FieldLabel htmlFor="password">Password</FieldLabel>
						<Input
							id="password"
							name="password"
							autoComplete="current-password"
							type="password"
							className="h-11 rounded-lg"
							required
						/>
					</Field>
					<Button
						className="h-11 w-full rounded-lg bg-indigo-600 text-white hover:bg-indigo-700"
						type="submit"
						disabled={loading || submitting}
					>
						{submitting ? "Signing in..." : "Sign in"}
					</Button>
				</FieldGroup>
			</form>
			<FieldDescription>
				New here?{" "}
				<Link
					className="font-semibold text-brand"
					href={authHref("/signup", returnTo)}
				>
					Create an account
				</Link>
			</FieldDescription>
		</div>
	);
}
