import { useState } from "react";
import {
  Alert,
  Pressable,
  ScrollView,
  Text,
  View
} from "react-native";
import { useAuth } from "@/lib/auth";
import { useData } from "@/lib/data";
import { useTheme } from "@/lib/theme";

export default function WatchlistConflict() {
  const { token } = useAuth();
  const {
  conflict,
  refreshConflict,
  applyConflict,
  discardConflict,
  isApplyingConflict
} = useData();
const t = useTheme();

const [isRefreshing, setIsRefreshing] = useState(false);
const [isDiscarding, setIsDiscarding] = useState(false);
const [error, setError] = useState<string | null>(null);

const handleRefresh = async () => {
  if (isRefreshing || isApplyingConflict) return;

  setIsRefreshing(true);
  setError(null);

  try {
    await refreshConflict();
  } catch (e) {
    setError(
      e instanceof Error ? e.message : "Unable to retrieve watchlist."
    );
  } finally {
    setIsRefreshing(false);
  }
};
const handleApply = async () => {
  if (isRefreshing || isApplyingConflict) return;

  setError(null);

  try {
    await applyConflict();
  } catch (e) {
    setError(
      e instanceof Error
        ? e.message
        : "Unable to apply merged changes."
    );
  }
};
const handleDiscard = () => {
  if (isRefreshing || isApplyingConflict || isDiscarding) return;

  Alert.alert(
    "Discard pending changes?",
    "Your requested changes will be abandoned and the latest server watchlist will be loaded.",
    [
      {
        text: "Cancel",
        style: "cancel"
      },
      {
        text: "Discard",
        style: "destructive",
        onPress: async () => {
          setIsDiscarding(true);
          setError(null);

          try {
            await discardConflict();
          } catch (e) {
            setError(
              e instanceof Error
                ? e.message
                : "Unable to discard changes."
            );
          } finally {
            setIsDiscarding(false);
          }
        }
      }
    ]
  );
};
  if (!token || !conflict) return null;

  return (
<ScrollView
  style={{
    backgroundColor: t.warnBg,
    borderColor: t.warn,
    borderWidth: 1,
    borderRadius: 12,
    margin: 12,
    maxHeight: "60%",
    flexGrow: 0,
  }}
  contentContainerStyle={{
    padding: 16,
    gap: 8,
  }}
>
      <Text
        style={{
          color: t.warn,
          fontSize: 17,
          fontWeight: "700",
        }}
      >
        Watchlist conflict
      </Text>

      <Text style={{ color: t.ink }}>
        "{conflict.watchlistName}" was modified
        in another session.
      </Text>

      <Text style={{ color: t.ink2 }}>
        Your requested changes have been preserved.
      </Text>

      <Text style={{ color: t.ink, fontWeight: "600" }}>
        Original tickers
      </Text>

      <Text style={{ color: t.ink2 }}>
        {conflict.originalTickers.join(", ") || "None"}
      </Text>

      <Text style={{ color: t.ink, fontWeight: "600" }}>
        Your requested tickers
      </Text>

      <Text style={{ color: t.ink2 }}>
        {conflict.intendedTickers.join(", ") || "None"}
      </Text>
      <Pressable
  accessibilityRole="button"
  disabled={isRefreshing || isApplyingConflict}
  onPress={handleRefresh}
  style={{
    backgroundColor: t.accent,
    padding: 12,
    borderRadius: 8,
    alignItems: "center",
    opacity: isRefreshing || isApplyingConflict ? 0.5 : 1,
  }}
>
  <Text style={{ color: t.accentInk, fontWeight: "600" }}>
    {isRefreshing
      ? "Retrieving..."
      : "Retrieve Latest Version"}
  </Text>
</Pressable>
{conflict.latestVersion !== undefined &&
  conflict.latestTickers !== undefined &&
  conflict.mergedTickers !== undefined && (
    <View style={{ gap: 8, marginTop: 8 }}>
      <Text style={{ color: t.ink, fontWeight: "600" }}>
        Latest server tickers
      </Text>

      <Text style={{ color: t.ink2 }}>
        {conflict.latestTickers.join(", ") || "None"}
      </Text>

      <View
        style={{
          backgroundColor: t.card,
          borderColor: t.rule,
          borderWidth: 1,
          borderRadius: 8,
          padding: 12,
          gap: 6,
        }}
      >
        <Text style={{ color: t.up, fontWeight: "700" }}>
          Proposed merged tickers
        </Text>

        <Text style={{ color: t.ink }}>
          {conflict.mergedTickers.join(", ") || "None"}
        </Text>

        <Text style={{ color: t.muted, fontSize: 12 }}>
          Latest server version: {conflict.latestVersion}
        </Text>
        <Pressable
  accessibilityRole="button"
  disabled={isRefreshing || isApplyingConflict}
  onPress={handleApply}
  style={{
    backgroundColor: t.accent,
    padding: 12,
    borderRadius: 8,
    alignItems: "center",
    marginTop: 8,
    opacity: isRefreshing || isApplyingConflict ? 0.5 : 1,
  }}
>
  <Text style={{ color: t.accentInk, fontWeight: "600" }}>
    {isApplyingConflict
      ? "Applying..."
      : "Apply Merged Changes"}
  </Text>
</Pressable>
      </View>
    </View>
  )}
  <Pressable
  accessibilityRole="button"
  disabled={isRefreshing || isApplyingConflict || isDiscarding}
  onPress={handleDiscard}
  style={{
    borderColor: t.down,
    borderWidth: 1,
    padding: 12,
    borderRadius: 8,
    alignItems: "center",
    marginTop: 8,
    opacity:
      isRefreshing || isApplyingConflict || isDiscarding
        ? 0.5
        : 1,
  }}
>
  <Text style={{ color: t.down, fontWeight: "600" }}>
    {isDiscarding ? "Discarding..." : "Discard Changes"}
  </Text>
</Pressable>
{error && (
  <Text accessibilityRole="alert" style={{ color: t.down }}>
    {error}
  </Text>
)}
    </ScrollView>
  );
}