import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";

export function UsernameField({ defaultValue }: { defaultValue?: string }) {
	return (
		<Field className="gap-2">
			<FieldLabel htmlFor="username">Username</FieldLabel>
			<Input
				id="username"
				name="username"
				autoComplete="username"
				autoCapitalize="none"
				spellCheck={false}
				pattern={"[A-Za-z0-9][A-Za-z0-9_\\-]{2,31}"}
				minLength={3}
				maxLength={32}
				defaultValue={defaultValue}
				aria-describedby="username-hint"
				className="h-11 rounded-lg"
				required
			/>
			<FieldDescription id="username-hint">
				Use 3–32 letters, numbers, underscores, or hyphens. Start with a letter
				or number.
			</FieldDescription>
		</Field>
	);
}
