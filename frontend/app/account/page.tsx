"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { toast } from "sonner";
import { useAuth } from "@/components/auth/AuthContext";
import { UsernameField } from "@/components/auth/UsernameField";
import { Button } from "@/components/ui/button";

export default function AccountPage() {
	const { user, loading, setUsername } = useAuth();
	const [saving, setSaving] = useState(false);

	async function handleSubmit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		if (saving) return;
		const username = String(
			new FormData(event.currentTarget).get("username") ?? "",
		);
		setSaving(true);
		try {
			await setUsername(username);
			toast.success("Username saved.");
		} catch (error) {
			toast.error(
				error instanceof Error
					? error.message
					: "Could not save your username.",
			);
		} finally {
			setSaving(false);
		}
	}

	return (
		<main className="relative mx-auto min-h-[calc(100svh-4rem)] max-w-[1200px] px-5 py-14 sm:px-8">
			<div className="max-w-md">
				<h1 className="text-4xl font-bold tracking-tighter">Your username</h1>
				{loading ? (
					<p className="mt-4 text-muted-foreground">Loading account…</p>
				) : user ? (
					<>
						<p className="mt-4 text-muted-foreground">
							Use it to sign in and identify your account in the navigation.
						</p>
						<form onSubmit={handleSubmit} className="mt-8 space-y-5">
							<UsernameField
								key={user.username}
								defaultValue={user.username ?? ""}
							/>
							<Button type="submit" disabled={saving}>
								{saving ? "Saving…" : "Save username"}
							</Button>
						</form>
					</>
				) : (
					<p className="mt-4 text-muted-foreground">
						<Link
							href="/login"
							className="font-semibold text-brand hover:underline"
						>
							Sign in
						</Link>{" "}
						to set your username.
					</p>
				)}
			</div>
		</main>
	);
}
