import { useEffect, useState } from "react";
import client from "../api/client";

export default function AnnouncementImageThumbnail({ image }) {
  const [source, setSource] = useState("");
  const [error, setError] = useState(false);

  useEffect(() => {
    let active = true;
    let objectUrl = "";
    setSource("");
    setError(false);

    if (image.file) {
      objectUrl = URL.createObjectURL(image.file);
      setSource(objectUrl);
    } else if (image.image_url) {
      client.get(image.image_url, { responseType: "blob" })
        .then(({ data }) => {
          if (!["image/png", "image/jpeg"].includes(data.type.split(";")[0].toLowerCase())) {
            throw new Error("Unsupported image type.");
          }
          if (!active) return;
          objectUrl = URL.createObjectURL(data);
          setSource(objectUrl);
        })
        .catch(() => {
          if (active) setError(true);
        });
    } else {
      setError(true);
    }

    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [image.file, image.image_url]);

  return (
    <div className="announcement-image-preview">
      {source
        ? <img src={source} alt="" />
        : <span className="muted">{error ? "Preview unavailable" : "Loading…"}</span>}
    </div>
  );
}
