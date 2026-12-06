const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class ApiRequestError extends Error {
	constructor(
		message: string,
		readonly status: number,
	) {
		super(message);
		this.name = "ApiRequestError";
	}
}

// No Login Response Interface because response returns No Content (204) on successful login
export interface LoginPayload {
	username: string;
	password: string;
}
export interface RegisterPayload {
	email: string;
	password: string;
	username: string;
}

export interface Account {
	id: string;
	email: string;
	username: string | null;
	is_active: boolean;
	is_verified: boolean;
	is_superuser: boolean;
}

async function responseError(response: Response, fallback: string) {
	const { detail } = await response.json().catch(() => ({}));
	const validationMessage = Array.isArray(detail) ? detail[0]?.msg : undefined;
	const message =
		typeof detail === "string"
			? detail
			: typeof validationMessage === "string"
				? validationMessage
				: fallback;
	return new ApiRequestError(message, response.status);
}

/**
 * Attempt to authenticate a user using a cookie-based session by POSTing form-encoded credentials.
 *
 * @param payload - Object containing `username` and `password` to submit for authentication
 * @returns `true` if authentication succeeded
 * @throws Error when the server responds with a non-ok status (the error message will prefer the server-provided `detail` when available) or when a network/error occurs
 *  * Note: fastapi-users with cookie-based authentication does not return any content in the response body.
 * Instead, it returns a 204 No Content status and sets the authentication cookie via the `Set-Cookie` header,
 * which is automatically handled by the browser when `credentials: "include"` is specified.
 */
export async function loginUser(payload: LoginPayload): Promise<boolean> {
	try {
		const formData = new URLSearchParams();
		formData.append("grant_type", "password");
		formData.append("username", payload.username);
		formData.append("password", payload.password);
		const response = await fetch(`${API_URL}/auth/cookie/login`, {
			method: "POST",
			headers: { "Content-Type": "application/x-www-form-urlencoded" },
			body: formData,
			credentials: "include",
		});
		if (!response.ok) {
			const data = await response.json().catch(() => {});
			throw new Error(
				data?.detail === "LOGIN_BAD_CREDENTIALS"
					? "Incorrect username, email, or password."
					: "Could not sign in. Please try again.",
			);
		}
		return true;
	} catch (error) {
		console.log("Error occurred while loginUser");
		throw error;
	}
}

/**
 * Create a new user account using the provided registration data.
 *
 * @param payload - Email, username, and password.
 * @returns The new account profile.
 * @throws Error if the registration request fails; message contains server `detail` when available
 */

export async function handleSignup(payload: RegisterPayload): Promise<Account> {
	const response = await fetch(`${API_URL}/auth/register`, {
		method: "POST",
		headers: {
			"Content-Type": "application/json",
		},
		body: JSON.stringify(payload),
	});

	if (!response.ok) {
		throw await responseError(response, "Registration failed");
	}

	return response.json();
}

/**
 * Retrieves the currently authenticated user's profile from the API.
 *
 * @returns The parsed JSON object representing the current user.
 * @throws Error when the request fails; the error message is the server's `detail` field when available.
 */
export async function getCurrentUser(): Promise<Account> {
	const response = await fetch(`${API_URL}/users/me`, {
		method: "GET",
		headers: {
			"Content-Type": "application/json",
		},
		credentials: "include",
	});

	if (!response.ok) {
		const data = await response.json().catch(() => ({}));
		throw new ApiRequestError(
			data.detail || "Fetching user failed",
			response.status,
		);
	}
	return await response.json();
}

export async function updateUsername(username: string): Promise<Account> {
	const response = await fetch(`${API_URL}/users/me`, {
		method: "PATCH",
		headers: { "Content-Type": "application/json" },
		credentials: "include",
		body: JSON.stringify({ username }),
	});
	if (!response.ok) {
		throw await responseError(response, "Could not save your username.");
	}
	return response.json();
}

/**
 * Logs out the current user by calling the API's cookie-based logout endpoint.
 *
 * @throws Error when the server responds with a non-ok status — the error message is the server's `detail` field if present, otherwise "Logout failed".
 * @throws Error rethrowing underlying network or unexpected errors encountered while performing the request.
 */
export async function logoutUser() {
	try {
		const response = await fetch(`${API_URL}/auth/cookie/logout`, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
			},
			credentials: "include",
		});

		if (!response.ok) {
			const data = await response.json().catch(() => ({}));
			throw new Error(data.detail || "Logout failed");
		}
	} catch (error) {
		console.error("Error occurred while logoutUser", error);
		throw error;
	}
}

/** One saved post. `post_id` is the `posts.id` in Supabase. */
export interface Bookmark {
	post_id: string;
	created_at: string;
}

/**
 * The signed-in user's saved posts, newest first.
 *
 * @throws Error when the request fails, including when the session is no longer
 * valid. The provider only calls this for a signed-in user, so a 401 must not
 * be interpreted as a genuinely empty saved list.
 */
export async function listBookmarks(): Promise<Bookmark[]> {
	const response = await fetch(`${API_URL}/bookmarks`, {
		method: "GET",
		headers: { "Content-Type": "application/json" },
		credentials: "include",
	});

	if (!response.ok) {
		const data = await response.json().catch(() => ({}));
		throw new ApiRequestError(
			response.status === 401
				? "Your session expired. Sign in again to load saved posts."
				: data.detail || "Fetching saved posts failed",
			response.status,
		);
	}

	return await response.json();
}

/**
 * Save a post for the signed-in user. Idempotent on the server.
 *
 * @throws Error if the user is not signed in or the request fails.
 */
export async function saveBookmark(postId: string): Promise<void> {
	const response = await fetch(`${API_URL}/bookmarks/${postId}`, {
		method: "PUT",
		credentials: "include",
	});

	if (!response.ok) {
		throw new Error(
			response.status === 401
				? "Sign in to save posts"
				: "Could not save this post",
		);
	}
}

/**
 * Remove a post from the signed-in user's saved list. Idempotent on the server.
 *
 * @throws Error if the user is not signed in or the request fails.
 */
export async function removeBookmark(postId: string): Promise<void> {
	const response = await fetch(`${API_URL}/bookmarks/${postId}`, {
		method: "DELETE",
		credentials: "include",
	});

	if (!response.ok) {
		throw new Error(
			response.status === 401
				? "Sign in to manage saved posts"
				: "Could not remove this post",
		);
	}
}

export interface LikeState {
	count: number;
	liked: boolean;
}

export async function getPostLikes(
	postId: string,
	signal: AbortSignal,
): Promise<LikeState> {
	const response = await fetch(`${API_URL}/likes/${postId}`, {
		credentials: "include",
		cache: "no-store",
		signal,
	});
	if (!response.ok) {
		throw await responseError(response, "Could not load likes.");
	}
	return response.json();
}

export async function setPostLike(
	postId: string,
	liked: boolean,
): Promise<LikeState> {
	const response = await fetch(`${API_URL}/likes/${postId}`, {
		method: liked ? "PUT" : "DELETE",
		credentials: "include",
	});
	if (!response.ok) {
		throw await responseError(response, "Could not update your like.");
	}
	return response.json();
}
