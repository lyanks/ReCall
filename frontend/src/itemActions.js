import { api } from "./api.js";
import { notifyChanged, showToast } from "./toast.jsx";

/** Delete at once and offer "Undo" for a few seconds (the server keeps the material for 10 minutes). */
export async function deleteWithUndo(item, t) {
  await api(`/items/${item.id}`, { method: "DELETE" });
  notifyChanged();
  const title = item.title && item.title !== item.url ? item.title : t("undo.thisItem");
  showToast({
    text: t("undo.deleted", { title: title.length > 60 ? `${title.slice(0, 58)}…` : title }),
    action: t("undo.undo"),
    failText: t("undo.failed"),
    onAction: async () => {
      await api(`/items/${item.id}/restore`, { method: "POST" });
      notifyChanged();
      showToast({ text: t("undo.restored"), ms: 3000 });
    },
  });
}

export const itemHref = (item) => `#/item/${item.id}`;
