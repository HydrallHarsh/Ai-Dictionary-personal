"use client";

import { createContext, useContext, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import {
	type Account,
	ApiRequestError,
	getCurrentUser,
	handleSignup,
	loginUser,
	logoutUser,
	type RegisterPayload,
	updateUsername,
} from "@/lib/api";

interface AuthContextType {
	user: Account | null;
	loading: boolean;
	refreshSession: () => Promise<Account | null>;
	loginAction: (identifier: string, password: string) => Promise<void>;
	logoutAction: () => Promise<void>;
	registerAction: (payload: RegisterPayload) => Promise<void>;
	setUsername: (username: string) => Promise<void>;
}
// Creating Auth Context
const AuthContext = createContext<AuthContextType | null>(null);

/**
 * Provides authentication state and actions to descendant components.
 *
 * Restores the current user on mount, and exposes `user`, `loading`,
 * `refreshSession`, `loginAction`, `logoutAction`, and `registerAction` through
 * context.
 *
 * @returns A React context provider element that supplies authentication state and actions to its children
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
	const [user, setUser] = useState<Account | null>(null);
	const [loading, setLoading] = useState(true);
	const authGeneration = useRef(0);

	useEffect(() => {
		const generation = authGeneration.current;
		let cancelled = false;
		const isCurrent = () => !cancelled && authGeneration.current === generation;

		const restoreSession = async () => {
			try {
				const currUser = await getCurrentUser();
				if (isCurrent()) setUser(currUser);
			} catch {
				// Silently fail - this is expected for users without an active session
				if (isCurrent()) setUser(null);
			} finally {
				if (isCurrent()) setLoading(false);
			}
		};
		restoreSession();
		return () => {
			cancelled = true;
		};
	}, []);

	async function loginAction(identifier: string, password: string) {
		let generation = authGeneration.current;
		setLoading(true);
		try {
			console.log("loginAction called in AuthProvider");
			await loginUser({
				username: identifier,
				password: password,
			});
			generation = ++authGeneration.current;
			const currUser = await getCurrentUser();
			if (authGeneration.current === generation) setUser(currUser);
		} finally {
			if (authGeneration.current === generation) setLoading(false);
		}
	}

	async function refreshSession(): Promise<Account | null> {
		const generation = authGeneration.current;
		try {
			const currUser = await getCurrentUser();
			if (authGeneration.current !== generation) return null;
			setUser(currUser);
			return currUser;
		} catch (error) {
			if (authGeneration.current !== generation) return null;
			if (error instanceof ApiRequestError && error.status === 401) {
				setUser(null);
				return null;
			}
			throw error;
		}
	}

	async function logoutAction() {
		try {
			await logoutUser();
			authGeneration.current += 1;
			setUser(null);
			setLoading(false);
		} catch (error) {
			toast.error(error instanceof Error ? error.message : "Logout failed");
			console.error("Logout failed in AuthProvider", error);
			throw error;
		}
	}

	async function registerAction(payload: RegisterPayload) {
		await handleSignup(payload);
		try {
			await loginAction(payload.email, payload.password);
		} catch (loginError) {
			toast.error(
				"Registration succeeded, but auto-login failed. Please log in manually.",
			);
			console.log("Auto-login failed after registration", loginError);
		}
	}

	async function setUsername(username: string) {
		const generation = authGeneration.current;
		const updated = await updateUsername(username);
		if (authGeneration.current === generation) {
			setUser((current) => (current?.id === updated.id ? updated : current));
		}
	}
	return (
		<AuthContext.Provider
			value={{
				user,
				loading,
				refreshSession,
				loginAction,
				logoutAction,
				registerAction,
				setUsername,
			}}
		>
			{children}
		</AuthContext.Provider>
	);
}

/**
 * Access the authentication context provided by AuthProvider.
 *
 * @returns The current authentication context with `user`, `loading`, `loginAction`, `logoutAction`, and `registerAction`.
 * @throws Error if called outside of an AuthProvider.
 */
export function useAuth() {
	const ctx = useContext(AuthContext);
	if (!ctx) {
		throw new Error("useAuth must be used within AuthProvider");
	}
	return ctx;
}
