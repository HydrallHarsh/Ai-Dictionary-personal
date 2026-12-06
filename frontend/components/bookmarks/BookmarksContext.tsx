"use client";

import {
	createContext,
	useCallback,
	useContext,
	useEffect,
	useMemo,
	useRef,
	useState,
} from "react";
import { toast } from "sonner";
import { useAuth } from "@/components/auth/AuthContext";
import {
	ApiRequestError,
	listBookmarks,
	removeBookmark,
	saveBookmark,
} from "@/lib/api";

/**
 * The signed-in user's saved post ids.
 *
 * Ids live here rather than in each button so the article page's toggle and the
 * saved list can't disagree: saving from one updates the other without a
 * refetch. Only ids are held — the post rows themselves are read from Supabase
 * by whichever page needs them.
 *
 * The list is restored once per sign-in, not on every mount, so navigating
 * between articles doesn't re-request it.
 */

interface BookmarksContextType {
	/** Newest first, as the API returns them. */
	savedIds: string[];
	loading: boolean;
	restoreError: { message: string; sessionExpired: boolean } | null;
	isSaved: (postId: string) => boolean;
	retryRestore: () => Promise<void>;
	toggle: (postId: string) => Promise<void>;
}

const BookmarksContext = createContext<BookmarksContextType | null>(null);

export function BookmarksProvider({ children }: { children: React.ReactNode }) {
	const { user, refreshSession } = useAuth();
	const [savedIds, setSavedIds] = useState<string[]>([]);
	const [savedIdsFor, setSavedIdsFor] = useState<string | null>(null);
	const [loading, setLoading] = useState(false);
	const [restoreError, setRestoreError] = useState<{
		userId: string;
		message: string;
		sessionExpired: boolean;
	} | null>(null);

	const restoreRequest = useRef(0);
	// Ids with a request in flight. A second click on the same button would
	// otherwise race its own first request and end up in the wrong state.
	const pending = useRef(new Set<string>());
	const userId = user?.id ?? null;
	const currentUserId = useRef(userId);
	currentUserId.current = userId;
	const currentSavedIds = user?.id === savedIdsFor ? savedIds : [];
	const currentRestoreError =
		restoreError?.userId === user?.id ? restoreError : null;
	const isLoading =
		loading || Boolean(user && savedIdsFor !== user.id && !currentRestoreError);

	const loadSavedIds = useCallback(async (userId: string, retry = false) => {
		const request = ++restoreRequest.current;
		const isCurrent = () =>
			restoreRequest.current === request && currentUserId.current === userId;
		setSavedIds([]);
		setSavedIdsFor(userId);
		setRestoreError(null);
		setLoading(true);

		try {
			const bookmarks = await listBookmarks();
			if (isCurrent()) {
				setSavedIds(bookmarks.map((bookmark) => bookmark.post_id));
			}
		} catch (error) {
			if (isCurrent()) {
				setRestoreError({
					userId,
					message:
						error instanceof Error
							? error.message
							: "Could not load your saved posts",
					sessionExpired:
						error instanceof ApiRequestError && error.status === 401,
				});
				if (retry) {
					toast.error("Saved posts still aren't available. Try again shortly.");
				}
			}
		} finally {
			if (isCurrent()) {
				setLoading(false);
			}
		}
	}, []);

	useEffect(() => {
		if (!userId) {
			restoreRequest.current += 1;
			setSavedIds([]);
			setSavedIdsFor(null);
			setRestoreError(null);
			setLoading(false);
			return;
		}

		void loadSavedIds(userId);
		return () => {
			restoreRequest.current += 1;
		};
	}, [userId, loadSavedIds]);

	const isSaved = useCallback(
		(postId: string) => currentSavedIds.includes(postId),
		[currentSavedIds],
	);

	const retryRestore = useCallback(async () => {
		if (!userId || isLoading) {
			return;
		}

		const request = restoreRequest.current;
		const isCurrent = () =>
			restoreRequest.current === request && currentUserId.current === userId;

		if (currentRestoreError?.sessionExpired) {
			try {
				const refreshedUser = await refreshSession();
				if (refreshedUser?.id !== userId) {
					return;
				}
			} catch (error) {
				if (isCurrent()) {
					toast.error(
						error instanceof Error
							? error.message
							: "Could not check your sign-in status",
					);
				}
				return;
			}
		}

		if (isCurrent()) {
			await loadSavedIds(userId, true);
		}
	}, [currentRestoreError, isLoading, loadSavedIds, refreshSession, userId]);

	const toggle = useCallback(
		async (postId: string) => {
			if (!user) {
				toast.error("Sign in to save posts");
				return;
			}
			const requestKey = `${user.id}:${postId}`;
			if (pending.current.has(requestKey)) {
				return;
			}

			const wasSaved = currentSavedIds.includes(postId);
			pending.current.add(requestKey);

			// Optimistic: the button flips on click and flips back if the request
			// fails. The alternative — waiting for the round trip — makes a button
			// that does nothing for a third of a second.
			setSavedIdsFor(user.id);
			setSavedIds((current) => {
				const currentForUser = savedIdsFor === user.id ? current : [];
				return wasSaved
					? currentForUser.filter((id) => id !== postId)
					: [postId, ...currentForUser];
			});

			try {
				if (wasSaved) {
					await removeBookmark(postId);
					if (currentUserId.current === user.id) {
						toast.success("Removed from saved");
					}
				} else {
					await saveBookmark(postId);
					if (currentUserId.current === user.id) {
						toast.success("Saved for later");
					}
				}
			} catch (error) {
				if (currentUserId.current === user.id) {
					setSavedIdsFor(user.id);
					setSavedIds((current) =>
						wasSaved
							? [postId, ...current.filter((id) => id !== postId)]
							: current.filter((id) => id !== postId),
					);
					toast.error(
						error instanceof Error
							? error.message
							: "Could not update saved posts",
					);
				}
			} finally {
				pending.current.delete(requestKey);
			}
		},
		[currentSavedIds, savedIdsFor, user],
	);

	const value = useMemo(
		() => ({
			savedIds: currentSavedIds,
			loading: isLoading,
			restoreError: currentRestoreError,
			isSaved,
			retryRestore,
			toggle,
		}),
		[
			currentSavedIds,
			isLoading,
			currentRestoreError,
			isSaved,
			retryRestore,
			toggle,
		],
	);

	return (
		<BookmarksContext.Provider value={value}>
			{children}
		</BookmarksContext.Provider>
	);
}

export function useBookmarks() {
	const ctx = useContext(BookmarksContext);
	if (!ctx) {
		throw new Error("useBookmarks must be used within BookmarksProvider");
	}
	return ctx;
}
