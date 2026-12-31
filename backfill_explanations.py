from app.database import close_pool, get_connection
from app.logger import logger
from app.rag import retrieve_knowledge
from app.llm import generate_maintenance_explanation


def backfill_explanations():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id,
                    machine_type,
                    air_temp,
                    process_temp,
                    rotational_speed,
                    torque,
                    tool_wear,
                    prediction,
                    probability,
                    risk_level
                FROM predictions
                WHERE ai_explanation IS NULL
                   OR TRIM(ai_explanation) = ''
                ORDER BY id ASC
                """
            )
            predictions = cur.fetchall()

    print(f"\nFound {len(predictions)} predictions without explanations.\n")

    if not predictions:
        print("Nothing to backfill.")
        close_pool()
        return

    successful = 0
    failed = 0

    for index, row in enumerate(predictions, start=1):
        (
            prediction_id,
            machine_type,
            air_temp,
            process_temp,
            rotational_speed,
            torque,
            tool_wear,
            prediction,
            probability,
            risk_level,
        ) = row

        print(
            f"[{index}/{len(predictions)}] "
            f"Generating explanation for prediction ID {prediction_id}..."
        )

        try:
            query_parts = [prediction or "", risk_level or ""]
            if torque and torque > 50:
                query_parts.append("torque power overload")
            if tool_wear and tool_wear > 180:
                query_parts.append("tool wear replacement")
            if air_temp and process_temp and (process_temp - air_temp) < 10:
                query_parts.append("cooling temperature dissipation")
            if len(query_parts) == 2:
                query_parts.append("torque rotational speed tool wear temperature")
            query = " ".join(part for part in query_parts if part)

            knowledge = retrieve_knowledge(query)

            machine_data = {
                "air_temp": air_temp,
                "process_temp": process_temp,
                "rotational_speed": rotational_speed,
                "torque": torque,
                "tool_wear": tool_wear,
                "machine_type": machine_type,
            }

            ai_explanation = generate_maintenance_explanation(
                prediction=prediction,
                probability=probability,
                risk_level=risk_level,
                machine_data=machine_data,
                retrieved_knowledge=knowledge,
            )

            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE predictions
                        SET ai_explanation = %s
                        WHERE id = %s
                        """,
                        (ai_explanation, prediction_id),
                    )
                conn.commit()

            successful += 1
            print(f"    ✓ Updated prediction ID {prediction_id}")

        except Exception:
            failed += 1
            logger.exception("Failed backfill for prediction ID %s", prediction_id)
            print(f"    ✗ Failed prediction ID {prediction_id} (see logs)")

    close_pool()

    print("\n========================================")
    print("BACKFILL COMPLETE")
    print("========================================")
    print(f"Successful: {successful}")
    print(f"Failed:     {failed}")
    print(f"Total:      {len(predictions)}")
    print("========================================\n")


if __name__ == "__main__":
    backfill_explanations()
