import { Field } from "@/components/form";

type Props = { nameLabel?: string; name?: string; address?: string };

export function LoginFields({ nameLabel = "Name", name, address }: Props) {
  return (
    <>
      <Field label={nameLabel} name="name" defaultValue={name} maxLength={100} required autoComplete="off" />
      <Field
        label="Sign-in address"
        name="sign_in_url"
        defaultValue={address}
        placeholder="example.com/login"
        problems={["unusable_address"]}
        required
        inputMode="url"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
      />
    </>
  );
}
