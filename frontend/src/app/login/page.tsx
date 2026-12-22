"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Logo } from "@/components/logo";
import { Callout } from "@/components/ui/blocks";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/primitives";
import { api, errorMessage } from "@/lib/api-client";
import { keys } from "@/lib/queries";
import type { User } from "@/lib/types";

const schema = z.object({
  email: z.string().trim().min(1, "Enter your email address.").email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});
type Values = z.infer<typeof schema>;

export default function LoginPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema) });

  async function onSubmit(values: Values) {
    setError(null);
    try {
      const user = await api.post<User>("/auth/login", values);
      qc.setQueryData(keys.me, user);
      router.replace("/");
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-sidebar px-4 py-12">
      <div className="w-full max-w-[26rem] animate-in">
        <div className="rounded-lg border bg-background px-8 pt-10 pb-8 shadow-md sm:px-10">
          <div className="flex flex-col items-center text-center">
            <Logo className="items-center" />
            <h1 className="mt-8 font-serif text-title text-primary">Candidate reports</h1>
            <p className="mt-1 text-small text-muted-foreground">Sign in with the account your administrator gave you.</p>
          </div>

          <form onSubmit={handleSubmit(onSubmit)} className="mt-8 space-y-4" noValidate>
            <Field id="email" label="Email" error={errors.email?.message}>
              <Input
                id="email"
                type="email"
                autoComplete="username"
                autoFocus
                aria-invalid={!!errors.email}
                aria-describedby={errors.email ? "email-error" : undefined}
                {...register("email")}
              />
            </Field>
            <Field id="password" label="Password" error={errors.password?.message}>
              <div className="relative">
                <Input
                  id="password"
                  type={show ? "text" : "password"}
                  autoComplete="current-password"
                  className="pr-10"
                  aria-invalid={!!errors.password}
                  aria-describedby={errors.password ? "password-error" : undefined}
                  {...register("password")}
                />
                <button
                  type="button"
                  onClick={() => setShow((s) => !s)}
                  aria-label={show ? "Hide password" : "Show password"}
                  aria-pressed={show}
                  className="absolute inset-y-0 right-0 grid w-10 place-items-center rounded-r-md text-muted-foreground hover:text-foreground"
                >
                  {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              </div>
            </Field>
            {error && <Callout tone="danger" title={error} />}
            <Button type="submit" variant="primary" size="lg" className="w-full" loading={isSubmitting}>
              {isSubmitting ? "Signing in…" : "Sign in"}
            </Button>
          </form>
        </div>
        <p className="mt-6 text-center text-caption text-sidebar-muted">
          Candidate data is confidential.
        </p>
      </div>
    </main>
  );
}
