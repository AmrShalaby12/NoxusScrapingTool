"use client";
import { Plus, Users } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingRows } from "@/components/page-parts";
import { api, session } from "@/lib/api";

type Member = {
  id: string;
  role: string;
  user: { email: string; first_name: string };
};
export default function TeamPage() {
  const client = useQueryClient();
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const organization = session()?.organization;
  const members = useQuery({
    queryKey: ["members", organization],
    queryFn: () => api<Member[]>(`/organizations/${organization}/members`),
    enabled: Boolean(organization),
  });
  async function add(form: FormData) {
    setError("");
    try {
      await api(`/organizations/${organization}/members`, {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          role: form.get("role"),
        }),
      });
      setShow(false);
      client.invalidateQueries({ queryKey: ["members", organization] });
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Could not add member. The user must first register.",
      );
    }
  }
  return (
    <AppShell
      title="Team"
      actions={
        <Button onClick={() => setShow(!show)}>
          <Plus size={16} />
          Add member
        </Button>
      }
    >
      {show && (
        <form
          action={add}
          className="surface mb-6 flex flex-wrap items-end gap-4 p-5"
        >
          <label className="text-sm font-medium">
            User email
            <input
              name="email"
              type="email"
              className="mt-1 block rounded-md border border-line p-2"
              required
            />
          </label>
          <label className="text-sm font-medium">
            Role
            <select
              name="role"
              className="mt-1 block rounded-md border border-line p-2"
            >
              <option value="viewer">Viewer</option>
              <option value="developer">Developer</option>
              <option value="admin">Admin</option>
            </select>
          </label>
          <Button type="submit">Add</Button>
          {error && <p className="w-full text-sm text-red-700">{error}</p>}
        </form>
      )}
      {members.isLoading ? (
        <LoadingRows />
      ) : members.error ? (
        <ErrorState message={(members.error as Error).message} />
      ) : members.data?.length ? (
        <div className="surface divide-y divide-line">
          {members.data.map((member) => (
            <div
              className="flex items-center justify-between p-4"
              key={member.id}
            >
              <div className="flex items-center gap-3">
                <span className="grid h-9 w-9 place-items-center rounded-full bg-slate-100">
                  <Users size={16} />
                </span>
                <div>
                  <p className="text-sm font-medium">
                    {member.user.first_name || member.user.email}
                  </p>
                  <p className="text-xs text-slate-500">{member.user.email}</p>
                </div>
              </div>
              <span className="rounded bg-slate-100 px-2 py-1 text-xs capitalize text-slate-600">
                {member.role}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <EmptyState
          title="No team members"
          body="Invite registered collaborators and grant the least-privileged role they need."
        />
      )}
    </AppShell>
  );
}
